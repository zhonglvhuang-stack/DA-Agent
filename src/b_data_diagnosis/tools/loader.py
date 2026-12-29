# -*- coding: utf-8 -*-
"""B 岗 · 数据加载（loader）

职责（对照《五人分工 Vue 版》）：
  - 维护唯一的案例清单 cases.csv；
  - 读取登记案例的 CSV / JSON 文件，保留稳定的原始行标识 row_id；
  - 返回数据表、文件元信息（大小、sha256、编码、行列数）。

约束：
  - 原始文件只读：本模块只打开文件读取，不写入 data/raw；
  - 不猜、不改原始数据；读不了就抛出带错误码的 LoadError，由上层记录为失败样例。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# ------------------------------------------------------------------ 路径约定
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REGISTRY = ROOT / "data" / "cases" / "cases.csv"
DEFAULT_RAW = ROOT / "data" / "raw"

SUPPORTED_SUFFIXES = {".csv", ".json"}
ROW_ID = "row_id"

# cases.csv 必须具备的列（Vue 版：案例编号、文件、来源、许可、可用模式）
REQUIRED_REGISTRY_COLUMNS = [
    "case_id", "case_name", "platform", "source_url", "license",
    "case_dir", "files", "available_modes",
]


# ------------------------------------------------------------------ 错误类型
class LoadError(Exception):
    """加载失败：带机器可读的错误码，供日志/报告使用。"""

    def __init__(self, code: str, message: str, file: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.file = file

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "file": self.file}


# ------------------------------------------------------------------ 基础工具
def sha256_of(path: str | Path) -> str:
    """分块计算文件 sha256（用于运行前后的“原件不变”校验）。"""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _read_csv(path: Path) -> tuple[pd.DataFrame, str]:
    last_err: Exception | None = None
    # Kaggle 的旧 CSV 常是 cp1252 / latin-1（SMSSpamCollection.csv 就是），放在最后兜底
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp1252", "latin-1"):
        try:
            df = pd.read_csv(path, encoding=enc, low_memory=False)
            return df, enc
        except UnicodeDecodeError as exc:          # 编码不对，换下一种
            last_err = exc
            continue
        except pd.errors.EmptyDataError:
            raise LoadError("EMPTY_FILE", "CSV 文件为空，没有表头", path.name)
        except pd.errors.ParserError as exc:
            raise LoadError("CSV_PARSE_ERROR", f"CSV 解析失败：{exc}", path.name)
    raise LoadError("ENCODING_ERROR", f"无法用 utf-8/gb18030 解码：{last_err}", path.name)


def _read_json(path: Path) -> tuple[pd.DataFrame, str]:
    """支持：记录列表、NDJSON、以及含单个记录列表字段的对象。"""
    text = None
    enc_used = "utf-8-sig"
    for enc in ("utf-8-sig", "utf-8"):
        try:
            text = path.read_text(encoding=enc)
            enc_used = enc
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise LoadError("ENCODING_ERROR", "JSON 需为 UTF-8 编码", path.name)
    if not text.strip():
        raise LoadError("EMPTY_FILE", "JSON 文件为空", path.name)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        # 尝试 NDJSON（每行一个 JSON 对象）
        rows = []
        try:
            for ln in text.splitlines():
                ln = ln.strip()
                if ln:
                    rows.append(json.loads(ln))
            if rows:
                return pd.json_normalize(rows), "ndjson"
        except json.JSONDecodeError:
            pass
        raise LoadError("JSON_PARSE_ERROR", f"JSON 解析失败：{exc}", path.name)

    if isinstance(payload, list):
        if not payload or not all(isinstance(x, dict) for x in payload):
            raise LoadError("UNSUPPORTED_JSON_SHAPE",
                            "JSON 顶层应为记录列表，且每条为对象", path.name)
        df = pd.json_normalize(payload)
    elif isinstance(payload, dict):
        # 常见包装：{"data": [...]} / {"records": [...]} / {"rows": [...]}
        list_fields = [k for k, v in payload.items() if isinstance(v, list) and v
                       and all(isinstance(x, dict) for x in v)]
        if len(list_fields) == 1:
            df = pd.json_normalize(payload[list_fields[0]])
        elif all(isinstance(v, list) for v in payload.values()):
            df = pd.DataFrame(payload)           # 列式的 {"a": [...], "b": [...]}
        else:
            raise LoadError("UNSUPPORTED_JSON_SHAPE",
                            "JSON 对象里找不到唯一的记录列表字段", path.name)
    else:
        raise LoadError("UNSUPPORTED_JSON_SHAPE", "JSON 顶层类型不支持", path.name)
    return df, enc_used


# ------------------------------------------------------------------ 核心接口
def load_table(path: str | Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """读取单个 CSV/JSON 文件并附加稳定 row_id。

    Returns
    -------
    df : DataFrame   —— 第一列为 row_id（1 起、按文件原始顺序）
    meta : dict      —— file/format/size_bytes/sha256/encoding/row_count/column_count
    """
    p = Path(path)
    if not p.exists():
        raise LoadError("FILE_NOT_FOUND", "文件不存在", p.name)
    suffix = p.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise LoadError("UNSUPPORTED_FORMAT", f"暂不支持 {suffix} 文件", p.name)

    if suffix == ".csv":
        df, enc = _read_csv(p)
    else:
        df, enc = _read_json(p)

    if df.empty or df.shape[1] == 0:
        raise LoadError("EMPTY_FILE", "文件可解析，但没有数据行或没有列", p.name)

    df = df.reset_index(drop=True)
    df.columns = [str(c).strip() for c in df.columns]

    # 稳定的原始行标识（1 起，不随之后排序/过滤改变）
    if ROW_ID in df.columns:
        # 原始数据自带 row_id：改名为 orig_row_id，另加内部 row_id 以防冲突
        df = df.rename(columns={ROW_ID: "orig_row_id"})
    df.insert(0, ROW_ID, np.arange(1, len(df) + 1, dtype=np.int64))
    df = df.copy()          # 消除宽表 insert 后的 pandas 碎片警告

    meta: dict[str, Any] = {
        "file": p.name,
        "format": suffix.lstrip("."),
        "size_bytes": p.stat().st_size,
        "sha256": sha256_of(p),
        "encoding": enc,
        "row_count": int(len(df)),
        "column_count": int(df.shape[1] - 1),     # 不含 row_id
        "loaded_at": _now(),
    }
    return df, meta


# ------------------------------------------------------------------ 案例清单
def load_registry(path: str | Path | None = None) -> pd.DataFrame:
    """读取唯一的案例清单 cases.csv（B 维护）。缺列直接报错。"""
    p = Path(path) if path else DEFAULT_REGISTRY
    if not p.exists():
        raise LoadError("REGISTRY_NOT_FOUND", f"找不到案例清单：{p}", p.name)
    df = pd.read_csv(p, encoding="utf-8-sig", dtype=str).fillna("")
    missing = [c for c in REQUIRED_REGISTRY_COLUMNS if c not in df.columns]
    if missing:
        raise LoadError("REGISTRY_SCHEMA_ERROR", f"cases.csv 缺少列：{missing}", p.name)
    return df


def get_case(case_id: str, registry: str | Path | None = None) -> dict[str, str]:
    reg = load_registry(registry)
    hit = reg[reg["case_id"] == str(case_id)]
    if hit.empty:
        raise LoadError("CASE_NOT_FOUND", f"案例 {case_id} 不在 cases.csv 中")
    return hit.iloc[0].to_dict()


def _case_dir(row: dict[str, str], raw_root: str | Path | None) -> Path:
    base = Path(raw_root) if raw_root else DEFAULT_RAW
    cdir = (row.get("case_dir") or row["case_id"]).strip()
    return base / cdir


def load_case(case_id: str, *, registry: str | Path | None = None,
              raw_root: str | Path | None = None,
              file: str | None = None) -> dict[str, Any]:
    """读取登记案例的全部（或指定一个）文件。

    返回 {"case": row, "files": [{"file","df","meta"}], "errors": [LoadError.to_dict()]}
    """
    row = get_case(case_id, registry)
    cdir = _case_dir(row, raw_root)
    names = [f.strip() for f in str(row.get("files", "")).split(";") if f.strip()]
    if file:
        names = [file]
    if not names:
        raise LoadError("NO_FILES", f"案例 {case_id} 的 files 栏为空")
    out: dict[str, Any] = {"case": row, "files": [], "errors": []}
    for name in names:
        try:
            df, meta = load_table(cdir / name)
            meta["case_id"] = case_id
            out["files"].append({"file": name, "df": df, "meta": meta})
        except LoadError as exc:
            out["errors"].append(exc.to_dict())
    return out


__all__ = ["LoadError", "load_table", "load_registry", "get_case", "load_case",
           "sha256_of", "DEFAULT_REGISTRY", "DEFAULT_RAW", "ROW_ID"]
