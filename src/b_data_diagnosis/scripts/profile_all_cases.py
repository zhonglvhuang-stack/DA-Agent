# -*- coding: utf-8 -*-
"""B 岗 · 为本机可运行的 117 个 DCA-Bench case 批量生成数据画像。

产出（默认 reports/profiles/）：
  - <Platform>/<case_id>/<relative_file>.profile.json  每文件一份画像 JSON
  - summary_files.csv   全部文件的逐行汇总（含跳过/失败原因）
  - summary_cases.csv   117 个 case 的逐行汇总
  - summary.md          给报告/汇报用的汇总说明
  - summary.json        机器可读总览

画像逻辑复用 tools/loader.py 与 tools/profiler.py。
对超大文件（默认 >30MB）采用流式随机抽样画像，并在 profile 的 profile_scope /
sample 字段和汇总表里显式标记为 sampled，不冒充全量精确统计。

用法（在 data-governance-agent 目录）：
    python scripts/profile_all_cases.py
    python scripts/profile_all_cases.py --resume
    python scripts/profile_all_cases.py --full-max-mb 30 --sample-rows 5000
"""
from __future__ import annotations

import argparse
import csv
import gc
import heapq
import json
import os
import random
import re
import sys
import time
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DCA_DIR = ROOT / "dca-bench"
if not DCA_DIR.exists() and len(ROOT.parents) >= 2 and (ROOT.parents[1] / "dca-bench").exists():
    # DA-Agent 仓库布局：dca-bench 克隆在仓库根目录，脚本位于 src/b_data_diagnosis/scripts
    DCA_DIR = ROOT.parents[1] / "dca-bench"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.loader import LoadError, load_table, sha256_of  # noqa: E402
from tools.profiler import profile_dataframe, profile_to_json  # noqa: E402

TABULAR_EXTS = {".csv", ".json", ".jsonl", ".parquet"}
PLATFORM_ORDER = ["BigBench", "FiveThirtyEight", "GLI", "HuggingFace", "Kaggle"]
CSV_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "cp1252", "latin-1")


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _display_path(p: Path) -> str:
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


# ------------------------------------------------------------------ 数据读取辅助
def _prepare_df(df: pd.DataFrame) -> pd.DataFrame:
    """与 loader.load_table 相同的 row_id / 列名规范化。"""
    if df is None or df.empty or df.shape[1] == 0:
        raise LoadError("EMPTY_FILE", "文件可解析，但没有数据行或没有列")
    df = df.reset_index(drop=True)
    seen: dict[str, int] = {}
    cols: list[str] = []
    for c in df.columns:
        base = str(c).strip()
        seen[base] = seen.get(base, 0) + 1
        cols.append(base if seen[base] == 1 else f"{base}__{seen[base]}")
    df.columns = cols
    if "row_id" in df.columns:
        df = df.rename(columns={"row_id": "orig_row_id"})
    df.insert(0, "row_id", np.arange(1, len(df) + 1, dtype=np.int64))
    return df.copy()


def _base_meta(path: Path, fmt: str, encoding: str, rows: int, cols: int) -> dict[str, Any]:
    return {
        "file": path.name,
        "format": fmt,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_of(path),
        "encoding": encoding,
        "row_count": int(rows),
        "column_count": int(cols),
        "loaded_at": _now(),
    }


# ---------------------------- JSON 流式解析 / 随机蓄水池抽样
def _iter_json_array(path: Path, chunk_size: int = 1 << 20) -> Iterator[Any]:
    """流式解析顶层为 JSON 数组的文件（避免 271MB 文件整体 loads）。"""
    decoder = json.JSONDecoder()
    with open(path, "r", encoding="utf-8-sig") as f:
        buf = ""
        while True:
            piece = f.read(chunk_size)
            if not piece:
                raise LoadError("JSON_PARSE_ERROR", "JSON 数组未找到起始 '['", path.name)
            buf += piece
            stripped = buf.lstrip()
            if stripped:
                if stripped[0] != "[":
                    raise LoadError("UNSUPPORTED_JSON_SHAPE",
                                    "超大 JSON 仅支持顶层为记录数组", path.name)
                buf = stripped[1:]
                break
        while True:
            buf = buf.lstrip()
            if not buf:
                piece = f.read(chunk_size)
                if not piece:
                    return
                buf += piece
                continue
            if buf[0] == "]":
                return
            if buf[0] == ",":
                buf = buf[1:]
                continue
            while True:
                try:
                    obj, end = decoder.raw_decode(buf)
                    break
                except json.JSONDecodeError as exc:
                    piece = f.read(chunk_size)
                    if not piece:
                        raise LoadError("JSON_PARSE_ERROR", f"JSON 解析失败：{exc}", path.name)
                    buf += piece
            yield obj
            buf = buf[end:]


def _sample_json_array(path: Path, n_sample: int, seed: int) -> tuple[pd.DataFrame, int, str]:
    rng = random.Random(seed)
    heap: list[tuple[float, int, Any]] = []
    total = 0
    for i, obj in enumerate(_iter_json_array(path)):
        if not isinstance(obj, dict):
            raise LoadError("UNSUPPORTED_JSON_SHAPE",
                            "JSON 顶层数组元素不是对象，无法转成表", path.name)
        total = i + 1
        key = rng.random()
        if len(heap) < n_sample:
            heapq.heappush(heap, (-key, i, obj))
        elif key < -heap[0][0]:
            heapq.heapreplace(heap, (-key, i, obj))
    if total == 0:
        raise LoadError("EMPTY_FILE", "JSON 数组为空", path.name)
    selected = [obj for _, _, obj in sorted(heap, key=lambda x: x[1])]
    try:
        df = pd.json_normalize(selected)
    except Exception as exc:  # noqa: BLE001
        raise LoadError("JSON_PARSE_ERROR", f"JSON 记录展开失败：{exc}", path.name)
    return _prepare_df(df), total, "utf-8-sig"


def _iter_jsonl(path: Path, tolerant: bool = False,
                stats: dict[str, Any] | None = None) -> Iterator[dict[str, Any]]:
    if stats is None:
        stats = {}
    with open(path, "r", encoding="utf-8-sig") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                if tolerant:
                    stats["malformed_lines"] = stats.get("malformed_lines", 0) + 1
                    stats.setdefault("malformed_line_numbers", []).append(line_no)
                    continue
                raise LoadError("JSON_PARSE_ERROR",
                                f"第 {line_no} 行解析失败：{exc}", path.name)
            if not isinstance(obj, dict):
                if tolerant:
                    stats["malformed_lines"] = stats.get("malformed_lines", 0) + 1
                    stats.setdefault("malformed_line_numbers", []).append(line_no)
                    continue
                raise LoadError("UNSUPPORTED_JSON_SHAPE", "JSONL 每行应为对象", path.name)
            yield obj


def _sample_jsonl(path: Path, n_sample: int, seed: int
                  ) -> tuple[pd.DataFrame, int, str, dict[str, Any]]:
    rng = random.Random(seed)
    heap: list[tuple[float, int, Any]] = []
    total = 0
    stats: dict[str, Any] = {}
    for i, obj in enumerate(_iter_jsonl(path, tolerant=True, stats=stats)):
        total = i + 1
        key = rng.random()
        if len(heap) < n_sample:
            heapq.heappush(heap, (-key, i, obj))
        elif key < -heap[0][0]:
            heapq.heapreplace(heap, (-key, i, obj))
    if total == 0:
        raise LoadError("EMPTY_FILE", "JSONL 没有记录", path.name)
    selected = [obj for _, _, obj in sorted(heap, key=lambda x: x[1])]
    try:
        df = pd.json_normalize(selected)
    except Exception as exc:  # noqa: BLE001
        raise LoadError("JSON_PARSE_ERROR", f"JSONL 记录展开失败：{exc}", path.name)
    return _prepare_df(df), total, "utf-8-sig", stats


def _load_jsonl_full(path: Path) -> tuple[pd.DataFrame, dict[str, Any], dict[str, Any]]:
    stats: dict[str, Any] = {}
    rows = list(_iter_jsonl(path, tolerant=True, stats=stats))
    df = _prepare_df(pd.json_normalize(rows))
    return (df, _base_meta(path, "jsonl", "utf-8-sig", len(df), df.shape[1] - 1), stats)


def _read_json_text(path: Path) -> str:
    text = None
    for enc in ("utf-8-sig", "utf-8"):
        try:
            text = path.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise LoadError("ENCODING_ERROR", "JSON 需为 UTF-8 编码", path.name)
    if not text.strip():
        raise LoadError("EMPTY_FILE", "JSON 文件为空", path.name)
    return text


def _payload_to_df(payload: Any, path: Path) -> tuple[pd.DataFrame, str]:
    if isinstance(payload, list):
        if not payload:
            raise LoadError("EMPTY_FILE", "JSON 数组为空", path.name)
        if all(isinstance(x, dict) for x in payload):
            df = pd.json_normalize(payload)
            adapter = "list_of_objects"
        else:
            df = pd.DataFrame({"value": payload})
            adapter = "list_of_scalars_or_mixed"
    elif isinstance(payload, dict):
        dict_lists = [(k, v) for k, v in payload.items()
                      if isinstance(v, list) and v and all(isinstance(x, dict) for x in v)]
        if dict_lists:
            key, rows = max(dict_lists, key=lambda kv: len(kv[1]))
            df = pd.json_normalize(rows)
            adapter = f"largest_record_list_field:{key}"
        elif payload and all(not isinstance(v, (list, dict)) for v in payload.values()):
            # 映射/元数据型对象：转成 key/value 两列的键值表
            df = pd.DataFrame({"key": [str(k) for k in payload.keys()],
                               "value": list(payload.values())})
            adapter = "mapping_key_value"
        else:
            df = pd.json_normalize([payload])
            adapter = "single_record_object"
    else:
        df = pd.DataFrame({"value": [payload]})
        adapter = "scalar_json"
    return _prepare_df(df), adapter


def _load_generic_json(path: Path) -> tuple[pd.DataFrame, str]:
    """现有 loader 只接受记录列表/单记录列表字段；对其它合法 JSON 形状做画像兜底。"""
    try:
        payload = json.loads(_read_json_text(path))
    except json.JSONDecodeError as exc:
        raise LoadError("JSON_PARSE_ERROR", f"JSON 解析失败：{exc}", path.name)
    return _payload_to_df(payload, path)


def _load_json_repaired(path: Path) -> tuple[pd.DataFrame, str]:
    """极少数 task.json 在数组对象之间漏了逗号；只做这一种可证明的最小修复并标注。"""
    text = _read_json_text(path)
    try:
        payload = json.loads(text)
        adapter = "valid_json_generic"
    except json.JSONDecodeError as first_exc:
        repaired = re.sub(r"\}(\s*)\{", r"},\1{", text)
        if repaired == text:
            raise LoadError("JSON_PARSE_ERROR", f"JSON 解析失败：{first_exc}", path.name)
        try:
            payload = json.loads(repaired)
        except json.JSONDecodeError as exc:
            raise LoadError("JSON_PARSE_ERROR",
                            f"JSON 解析失败（最小修复后仍失败）：{exc}", path.name)
        adapter = "repaired_inserted_missing_comma_between_objects"
    df, shape_adapter = _payload_to_df(payload, path)
    return df, f"{adapter}; {shape_adapter}"


def _load_csv_tolerant(path: Path) -> tuple[pd.DataFrame, dict[str, Any], dict[str, Any]]:
    """CSV 解析失败时的兜底：自动识别分隔符（如 ';'）并用 Python 引擎跳过坏行。"""
    last_err: Exception | None = None
    for enc in CSV_ENCODINGS:
        bad_lines: list[list[str]] = []
        def _on_bad(line: list[str]) -> None:
            bad_lines.append(line)
            return None
        try:
            with open(path, "r", encoding=enc, newline="") as fh:
                sample = fh.read(65536)
            try:
                sep = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
            except csv.Error:
                sep = ","
            df = pd.read_csv(path, encoding=enc, sep=sep, engine="python",
                             on_bad_lines=_on_bad)
            df = _prepare_df(df)
            meta = _base_meta(path, "csv", enc, len(df), df.shape[1] - 1)
            note = {
                "parse_mode": "tolerant_csv_python_engine",
                "delimiter": sep,
                "skipped_bad_lines": len(bad_lines),
                "skipped_examples": [line[:8] for line in bad_lines[:5]],
            }
            return df, meta, note
        except UnicodeDecodeError as exc:
            last_err = exc
            continue
        except pd.errors.EmptyDataError:
            raise LoadError("EMPTY_FILE", "CSV 文件为空，没有表头", path.name)
        except Exception as exc:  # noqa: BLE001
            raise LoadError("CSV_PARSE_ERROR", f"宽容 CSV 解析也失败：{exc}", path.name)
    raise LoadError("ENCODING_ERROR", f"无法解码 CSV：{last_err}", path.name)


# ---------------------------- CSV 分块随机蓄水池抽样
def _sample_csv(path: Path, n_sample: int, seed: int,
                chunksize: int = 50000) -> tuple[pd.DataFrame, int, str]:
    rng = np.random.default_rng(seed)
    last_err: Exception | None = None
    for enc in CSV_ENCODINGS:
        reservoir: pd.DataFrame | None = None
        total = 0
        try:
            reader = pd.read_csv(path, encoding=enc, chunksize=chunksize,
                                 low_memory=False)
            for chunk in reader:
                total += len(chunk)
                chunk = chunk.copy()
                chunk["__rand__"] = rng.random(len(chunk))
                if reservoir is None:
                    combined = chunk
                else:
                    combined = pd.concat([reservoir, chunk], ignore_index=True)
                if len(combined) > n_sample:
                    combined = combined.nsmallest(n_sample, "__rand__")
                reservoir = combined
            if reservoir is None or total == 0:
                raise LoadError("EMPTY_FILE", "CSV 文件为空，没有数据行", path.name)
            reservoir = (reservoir.sort_values("__rand__")
                         .drop(columns=["__rand__"]).reset_index(drop=True))
            return _prepare_df(reservoir), total, enc
        except UnicodeDecodeError as exc:
            last_err = exc
            continue
        except pd.errors.EmptyDataError:
            raise LoadError("EMPTY_FILE", "CSV 文件为空，没有表头", path.name)
        except pd.errors.ParserError as exc:
            raise LoadError("CSV_PARSE_ERROR", f"CSV 解析失败：{exc}", path.name)
    raise LoadError("ENCODING_ERROR", f"无法解码 CSV：{last_err}", path.name)


# ---------------------------- Parquet（需要 pyarrow）
def _require_pyarrow():
    try:
        import pyarrow.parquet as pq  # type: ignore
    except Exception as exc:  # noqa: BLE001
        raise LoadError("MISSING_DEPENDENCY",
                        f"读取 Parquet 需要 pyarrow：{exc}") from exc
    return pq


def _load_parquet_full(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    _require_pyarrow()
    try:
        df = pd.read_parquet(path)
    except LoadError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise LoadError("PARQUET_PARSE_ERROR", f"Parquet 解析失败：{exc}", path.name)
    df = _prepare_df(df)
    return df, _base_meta(path, "parquet", "binary", len(df), df.shape[1] - 1)


def _sample_parquet(path: Path, n_sample: int, seed: int,
                    batch_size: int = 2000) -> tuple[pd.DataFrame, int, str]:
    pq = _require_pyarrow()
    try:
        pf = pq.ParquetFile(path)
        total = int(pf.metadata.num_rows)
        rng = np.random.default_rng(seed)
        reservoir: pd.DataFrame | None = None
        for batch in pf.iter_batches(batch_size=batch_size):
            chunk = batch.to_pandas()
            chunk = chunk.copy()
            chunk["__rand__"] = rng.random(len(chunk))
            if reservoir is None:
                combined = chunk
            else:
                combined = pd.concat([reservoir, chunk], ignore_index=True)
            if len(combined) > n_sample:
                combined = combined.nsmallest(n_sample, "__rand__")
            reservoir = combined
        if reservoir is None or total == 0:
            raise LoadError("EMPTY_FILE", "Parquet 没有数据行", path.name)
        reservoir = (reservoir.sort_values("__rand__")
                     .drop(columns=["__rand__"]).reset_index(drop=True))
        return _prepare_df(reservoir), total, "binary"
    except LoadError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise LoadError("PARQUET_PARSE_ERROR", f"Parquet 解析失败：{exc}", path.name)


# ------------------------------------------------------------------ 单文件画像
def profile_one(path: Path, platform: str, case_id: str, case_title: str,
                out_dir: Path, full_max_bytes: int, sample_rows: int,
                seed: int, resume: bool) -> dict[str, Any]:
    rel_file = path.name
    size = path.stat().st_size
    suffix = path.suffix.lower()
    profile_path = out_dir / platform / case_id / (rel_file + ".profile.json")

    result: dict[str, Any] = {
        "platform": platform, "case_id": case_id, "case_title": case_title,
        "file": rel_file, "extension": suffix or "(none)", "size_bytes": size,
        "format": suffix.lstrip("."), "status": "", "profile_scope": "",
        "rows": "", "columns": "", "missing_cells": "", "duplicate_rows": "",
        "numeric_columns": "", "text_columns": "", "encoding": "",
        "profile_path": "", "error_code": "", "error_message": "", "note": "",
        "duration_s": 0.0,
    }
    if suffix not in TABULAR_EXTS:
        result.update({"status": "skipped_non_tabular",
                       "error_code": "NOT_TABULAR",
                       "error_message": "非表格/代码/文档/压缩包，不做表画像"})
        return result

    t0 = time.time()
    if resume and profile_path.exists():
        try:
            profile = json.loads(profile_path.read_text(encoding="utf-8"))
            scope = profile.get("profile_scope", "full")
            result.update({
                "status": "profiled_sampled" if scope == "sample" else "profiled_full",
                "profile_scope": scope,
                "rows": profile.get("row_count", ""),
                "columns": profile.get("column_count", ""),
                "missing_cells": profile.get("missing_cells", ""),
                "duplicate_rows": profile.get("duplicate_summary", {}).get("duplicate_rows", ""),
                "numeric_columns": len(profile.get("numeric_summary", {})),
                "text_columns": sum(1 for c in profile.get("columns", []) if c.get("kind") == "text"),
                "encoding": profile.get("encoding", ""),
                "profile_path": _display_path(profile_path),
                "note": (json.dumps(profile.get("parse_note"), ensure_ascii=False)
                         if profile.get("parse_note") else
                         (profile.get("json_shape_adapter", "")
                          if "repaired" in str(profile.get("json_shape_adapter", "")) else
                          (f"malformed_lines_skipped={profile.get('sample', {}).get('malformed_lines_skipped')}"
                           if profile.get("sample", {}).get("malformed_lines_skipped") else ""))),
                "duration_s": 0.0,
            })
            return result
        except Exception:
            pass

    try:
        sample_meta = None
        json_adapter = None
        parse_note = None
        if size <= full_max_bytes:
            if suffix == ".csv":
                try:
                    df, meta = load_table(path)
                except LoadError as exc:
                    if exc.code != "CSV_PARSE_ERROR":
                        raise
                    df, meta, parse_note = _load_csv_tolerant(path)
            elif suffix == ".json":
                try:
                    df, meta = load_table(path)
                except LoadError as exc:
                    if exc.code == "UNSUPPORTED_JSON_SHAPE":
                        df, json_adapter = _load_generic_json(path)
                        meta = _base_meta(path, "json", "utf-8-sig",
                                          len(df), df.shape[1] - 1)
                    elif exc.code == "JSON_PARSE_ERROR":
                        df, json_adapter = _load_json_repaired(path)
                        meta = _base_meta(path, "json", "utf-8-sig",
                                          len(df), df.shape[1] - 1)
                    else:
                        raise
            elif suffix == ".jsonl":
                df, meta, jl_stats = _load_jsonl_full(path)
                if jl_stats.get("malformed_lines"):
                    parse_note = {"parse_mode": "tolerant_jsonl",
                                  "malformed_lines_skipped": jl_stats["malformed_lines"]}
            else:
                df, meta = _load_parquet_full(path)
            scope = "full"
        else:
            if suffix == ".csv":
                df, total, enc = _sample_csv(path, sample_rows, seed)
                strategy = "reservoir_rows_uniform_over_chunks"
            elif suffix == ".json":
                df, total, enc = _sample_json_array(path, sample_rows, seed)
                strategy = "reservoir_records_uniform_over_array"
            elif suffix == ".jsonl":
                df, total, enc, jl_stats = _sample_jsonl(path, sample_rows, seed)
                strategy = "reservoir_rows_uniform_over_lines"
            else:
                df, total, enc = _sample_parquet(path, sample_rows, seed)
                strategy = "reservoir_rows_uniform_over_batches"
            meta = _base_meta(path, suffix.lstrip("."), enc, len(df), df.shape[1] - 1)
            scope = "sample"
            sample_meta = {
                "strategy": strategy,
                "sampled_rows": int(len(df)),
                "source_rows": int(total),
                "source_rows_exact": True,
                "row_id_scope": "sample_local",
                "seed": seed,
                "note": ("文件超过 full_max_bytes，统计基于全文件均匀随机抽样，"
                         "不是全量精确值；row_id 为样本内编号"),
            }
            if suffix == ".jsonl" and jl_stats.get("malformed_lines"):
                sample_meta["malformed_lines_skipped"] = jl_stats["malformed_lines"]
                sample_meta["malformed_line_numbers_sample"] = jl_stats.get(
                    "malformed_line_numbers", [])[:5]

        profile = profile_dataframe(df, path.name, case_id=case_id)
        source_rows = int(profile["row_count"])
        if sample_meta:
            source_rows = int(sample_meta["source_rows"])
        elif parse_note and parse_note.get("parse_mode") == "tolerant_csv_python_engine":
            source_rows = int(profile["row_count"] + parse_note.get("skipped_bad_lines", 0))
        profile.update({
            "size_bytes": meta["size_bytes"],
            "sha256": meta["sha256"],
            "format": meta["format"],
            "encoding": meta["encoding"],
            "platform": platform,
            "case_title": case_title,
            "profile_scope": scope,
            "source_row_count": source_rows,
            "generated_by": "scripts/profile_all_cases.py",
        })
        if sample_meta:
            profile["sample"] = sample_meta
        if json_adapter:
            profile["json_shape_adapter"] = json_adapter
        if parse_note:
            profile["parse_note"] = parse_note

        profile_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = profile_path.with_suffix(profile_path.suffix + ".tmp")
        profile_to_json(profile, str(tmp))
        os.replace(tmp, profile_path)

        result.update({
            "status": "profiled_sampled" if scope == "sample" else "profiled_full",
            "profile_scope": scope,
            "rows": profile["row_count"],
            "columns": profile["column_count"],
            "missing_cells": profile["missing_cells"],
            "duplicate_rows": profile["duplicate_summary"]["duplicate_rows"],
            "numeric_columns": len(profile["numeric_summary"]),
            "text_columns": sum(1 for c in profile["columns"] if c.get("kind") == "text"),
            "encoding": meta["encoding"],
            "profile_path": _display_path(profile_path),
            "note": (json.dumps(parse_note, ensure_ascii=False) if parse_note else
                     (json_adapter if json_adapter and "repaired" in json_adapter else
                      (f"malformed_lines_skipped={sample_meta.get('malformed_lines_skipped')}"
                       if sample_meta and sample_meta.get("malformed_lines_skipped") else ""))),
        })
        del df
        gc.collect()
    except LoadError as exc:
        result.update({"status": "failed", "error_code": exc.code,
                       "error_message": exc.message})
    except MemoryError:
        result.update({"status": "failed", "error_code": "MEMORY_ERROR",
                       "error_message": "内存不足，画像失败"})
        gc.collect()
    except Exception as exc:  # noqa: BLE001
        result.update({"status": "failed", "error_code": type(exc).__name__,
                       "error_message": str(exc)[:300]})
        traceback.print_exc()
        gc.collect()
    result["duration_s"] = round(time.time() - t0, 2)
    return result


# ------------------------------------------------------------------ 汇总
def build_cases(platform: str, case_dir: Path, case_title: str,
                file_results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(file_results)
    tab = [r for r in file_results if r["extension"] in TABULAR_EXTS]
    full = [r for r in tab if r["status"] == "profiled_full"]
    sampled = [r for r in tab if r["status"] == "profiled_sampled"]
    failed = [r for r in tab if r["status"] == "failed"]
    skipped = [r for r in file_results if r["status"] == "skipped_non_tabular"]
    if not tab:
        status = "no_tabular_data"
    elif failed:
        status = "partial_with_failures"
    elif sampled:
        status = "complete_with_sampled"
    else:
        status = "complete_full"
    def _sum(rows: list[dict[str, Any]], key: str) -> int:
        return sum(int(r[key]) for r in rows if str(r.get(key, "")).isdigit())
    return {
        "platform": platform,
        "case_id": case_dir.name,
        "case_title": case_title,
        "total_files": total,
        "tabular_files": len(tab),
        "profiled_full": len(full),
        "profiled_sampled": len(sampled),
        "failed": len(failed),
        "skipped_non_tabular": len(skipped),
        "profiled_rows_sum": _sum(full + sampled, "rows"),
        "missing_cells_sum": _sum(full + sampled, "missing_cells"),
        "duplicate_rows_sum": _sum(full + sampled, "duplicate_rows"),
        "status": status,
    }


def _write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_summaries(out_dir: Path, file_results: list[dict[str, Any]],
                    case_rows: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    file_fields = ["platform", "case_id", "case_title", "file", "extension",
                   "size_bytes", "format", "status", "profile_scope", "rows",
                   "columns", "missing_cells", "duplicate_rows", "numeric_columns",
                   "text_columns", "encoding", "profile_path", "error_code",
                   "error_message", "note", "duration_s"]
    _write_csv(out_dir / "summary_files.csv", file_results, file_fields)
    case_fields = ["platform", "case_id", "case_title", "total_files",
                   "tabular_files", "profiled_full", "profiled_sampled", "failed",
                   "skipped_non_tabular", "profiled_rows_sum", "missing_cells_sum",
                   "duplicate_rows_sum", "status"]
    _write_csv(out_dir / "summary_cases.csv", case_rows, case_fields)

    status_counts = Counter(r["status"] for r in file_results)
    case_status = Counter(r["status"] for r in case_rows)
    by_platform: dict[str, Counter] = defaultdict(Counter)
    for r in case_rows:
        by_platform[r["platform"]][r["status"]] += 1
    summary = {
        "generated_at": _now(),
        "scope": "本机可运行的 DCA-Bench case（有本地数据文件的 case）",
        "policy": meta,
        "counts": {
            "cases": len(case_rows),
            "files_all": len(file_results),
            "file_status": dict(status_counts),
            "case_status": dict(case_status),
            "by_platform": {k: dict(v) for k, v in by_platform.items()},
        },
        "sampled_files": [
            {"platform": r["platform"], "case_id": r["case_id"], "file": r["file"],
             "size_bytes": r["size_bytes"], "rows": r["rows"]}
            for r in file_results if r["status"] == "profiled_sampled"
        ],
        "failed_files": [
            {"platform": r["platform"], "case_id": r["case_id"], "file": r["file"],
             "error_code": r["error_code"], "error_message": r["error_message"]}
            for r in file_results if r["status"] == "failed"
        ],
        "noted_files": [
            {"platform": r["platform"], "case_id": r["case_id"], "file": r["file"],
             "status": r["status"], "note": r["note"]}
            for r in file_results if r.get("note")
        ],
        "cases_without_tabular_data": [
            {"platform": r["platform"], "case_id": r["case_id"],
             "case_title": r["case_title"]}
            for r in case_rows if r["status"] == "no_tabular_data"
        ],
    }
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---------------- Markdown 报告
    lines: list[str] = []
    lines.append("# DCA-Bench 数据画像汇总（117 个本机可运行 case）\n")
    lines.append(f"- 生成时间：{summary['generated_at']}")
    lines.append(f"- 范围：{len(case_rows)} 个本地有数据的 case（{meta['root']}）")
    lines.append(f"- 产物：每文件画像 JSON：`reports/profiles/<Platform>/<case_id>/<file>.profile.json`")
    lines.append(f"- 全量阈值：≤{meta['full_max_bytes']} bytes 精确画像；"
                 f"更大文件使用 {meta['sample_rows']} 行均匀随机抽样（seed={meta['seed']}），标记为 sampled")
    lines.append(f"- 文件总数 {len(file_results)}："
                 + "，".join(f"{k}={v}" for k, v in sorted(status_counts.items())))
    lines.append(f"- case 总数 {len(case_rows)}："
                 + "，".join(f"{k}={v}" for k, v in sorted(case_status.items())))
    lines.append("")
    lines.append("## 分平台覆盖\n")
    lines.append("| 平台 | case 数 | " + " | ".join(sorted({r["status"] for r in case_rows})) + " |")
    lines.append("|---|---:|---:|" + "---:|" * (len({r["status"] for r in case_rows}) - 1))
    statuses = sorted({r["status"] for r in case_rows})
    for plat in PLATFORM_ORDER:
        if plat not in by_platform:
            continue
        c = by_platform[plat]
        lines.append(f"| {plat} | {sum(c.values())} | " + " | ".join(str(c.get(s, 0)) for s in statuses) + " |")
    lines.append("")
    if summary["sampled_files"]:
        lines.append("## 抽样画像文件（非全量精确统计）\n")
        lines.append("| 平台 | case_id | 文件 | 大小 MB | 抽样行数 |")
        lines.append("|---|---|---|---:|---:|")
        for r in summary["sampled_files"]:
            lines.append(f"| {r['platform']} | {r['case_id'][:8]} | {r['file']} | "
                         f"{r['size_bytes']/1e6:.1f} | {r['rows']} |")
        lines.append("")
    if summary["failed_files"]:
        lines.append("## 失败文件\n")
        lines.append("| 平台 | case_id | 文件 | 错误码 | 错误信息 |")
        lines.append("|---|---|---|---|---|")
        for r in summary["failed_files"]:
            lines.append(f"| {r['platform']} | {r['case_id'][:8]} | {r['file']} | "
                         f"{r['error_code']} | {r['error_message'][:120]} |")
        lines.append("")
    if summary["noted_files"]:
        lines.append("## 解析兜底 / 异常行说明（仍已生成画像）\n")
        lines.append("| 平台 | case_id | 文件 | 状态 | 说明 |")
        lines.append("|---|---|---|---|---|")
        for r in summary["noted_files"]:
            note = str(r["note"]).replace("|", "/").replace("\n", " ")[:180]
            lines.append(f"| {r['platform']} | {r['case_id'][:8]} | {r['file']} | {r['status']} | {note} |")
        lines.append("")
    lines.append("## 逐 case 汇总\n")
    lines.append("| 平台 | case_id | 标题 | 表格文件 | 全量 | 抽样 | 失败 | 跳过(非表格) | 画像行数合计 | 缺失单元合计 | 重复行合计 | 状态 |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for r in case_rows:
        title = " ".join(str(r["case_title"]).replace("|", "/").split())[:60]
        lines.append(
            f"| {r['platform']} | {r['case_id'][:8]} | {title} | {r['tabular_files']} | "
            f"{r['profiled_full']} | {r['profiled_sampled']} | {r['failed']} | "
            f"{r['skipped_non_tabular']} | {r['profiled_rows_sum']} | "
            f"{r['missing_cells_sum']} | {r['duplicate_rows_sum']} | {r['status']} |")
    lines.append("")
    if summary["cases_without_tabular_data"]:
        lines.append("## 无表格数据文件的 case（仅文档/代码/压缩包等）\n")
        for r in summary["cases_without_tabular_data"]:
            title = " ".join(str(r["case_title"]).split())
            lines.append(f"- {r['platform']} / `{r['case_id']}` — {title}")
        lines.append("")
    lines.append("## 口径说明\n")
    lines.append("- 画像由 `tools/loader.py` + `tools/profiler.py` 计算，不经过大模型。")
    lines.append("- 全量画像的缺失/重复/数值分布是精确统计；抽样画像的统计只代表样本，"
                 "且样本内 `row_id` 不是原始行号。")
    lines.append("- 非表格文件（md/py/zip/pdf 等）不生成数据画像 JSON，但在 summary_files.csv 中逐文件记录跳过原因。")
    lines.append("- Parquet/JSONL 为本次新增读取支持；Parquet 依赖 pyarrow。")
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ 主流程
def discover_cases() -> list[dict[str, Any]]:
    dca = DCA_DIR
    tasks = json.loads((dca / "benchmark/task_meta.json").read_text(encoding="utf-8"))["tasks"]
    meta = {t["id"]: t for t in tasks}
    cases: list[dict[str, Any]] = []
    pdir = dca / "benchmark/platforms"
    for platdir in pdir.iterdir():
        if not platdir.is_dir():
            continue
        fdir = platdir / "files"
        if not fdir.is_dir():
            continue
        for d in sorted(fdir.iterdir(), key=lambda p: p.name):
            if not (d.is_dir() and d.name in meta):
                continue
            files = sorted((p for p in d.rglob("*") if p.is_file()),
                           key=lambda p: (p.stat().st_size, str(p)))
            if not files:
                continue
            cases.append({
                "platform": platdir.name,
                "case_id": d.name,
                "case_title": meta[d.name].get("title", ""),
                "dir": d,
                "files": files,
            })
    order = {p: i for i, p in enumerate(PLATFORM_ORDER)}
    cases.sort(key=lambda c: (order.get(c["platform"], 99), c["case_id"]))
    return cases


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="DCA-Bench 117 case 数据画像批量作业")
    ap.add_argument("--out", default=str(ROOT / "reports/profiles"))
    ap.add_argument("--full-max-mb", type=float, default=30.0)
    ap.add_argument("--sample-rows", type=int, default=5000)
    ap.add_argument("--seed", type=int, default=20261229)
    ap.add_argument("--resume", action="store_true", help="已有 profile.json 则跳过重算")
    ap.add_argument("--max-files", type=int, default=0, help="仅处理前 N 个表格文件（调试用）")
    args = ap.parse_args(argv)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    full_max_bytes = int(args.full_max_mb * 1_000_000)
    cases = discover_cases()

    jobs: list[tuple[Path, str, str, str]] = []
    for c in cases:
        for p in c["files"]:
            jobs.append((p, c["platform"], c["case_id"], c["case_title"]))
    # 小文件先跑：快速建立覆盖，再处理大文件；非表格文件直接记录
    jobs.sort(key=lambda x: (x[0].suffix.lower() not in TABULAR_EXTS,
                             x[0].stat().st_size))
    if args.max_files > 0:
        tab = [j for j in jobs if j[0].suffix.lower() in TABULAR_EXTS][:args.max_files]
        jobs = tab

    print(f"cases={len(cases)} files={len(jobs)} full_max_bytes={full_max_bytes} "
          f"sample_rows={args.sample_rows} out={out_dir}", flush=True)
    results: list[dict[str, Any]] = []
    for i, (path, platform, case_id, case_title) in enumerate(jobs, 1):
        rel = path.relative_to(DCA_DIR / "benchmark/platforms")
        print(f"[{i}/{len(jobs)}] {platform}/{case_id[:8]}/{path.name} "
              f"({path.stat().st_size/1e6:.2f}MB) ...", flush=True)
        r = profile_one(path, platform, case_id, case_title, out_dir,
                        full_max_bytes, args.sample_rows, args.seed, args.resume)
        print(f"    -> {r['status']} rows={r['rows']} cols={r['columns']} "
              f"{r['duration_s']}s {r['error_code']} {r['error_message'][:100]}", flush=True)
        results.append(r)
        # 每完成一个表格文件就落一次文件级汇总，崩溃也可查看进度
        if path.suffix.lower() in TABULAR_EXTS:
            fields = ["platform", "case_id", "case_title", "file", "extension",
                      "size_bytes", "format", "status", "profile_scope", "rows",
                      "columns", "missing_cells", "duplicate_rows", "numeric_columns",
                      "text_columns", "encoding", "profile_path", "error_code",
                      "error_message", "note", "duration_s"]
            _write_csv(out_dir / "summary_files.csv", results, fields)

    # 若 max_files 调试，仅对已见 case 汇总
    by_case: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in results:
        by_case[(r["platform"], r["case_id"])].append(r)
    case_rows: list[dict[str, Any]] = []
    for c in cases:
        key = (c["platform"], c["case_id"])
        if key in by_case:
            case_rows.append(build_cases(c["platform"], c["dir"], c["case_title"], by_case[key]))
    meta = {
        "root": str(ROOT), "out_dir": str(out_dir),
        "full_max_bytes": full_max_bytes, "sample_rows": args.sample_rows,
        "seed": args.seed, "resume": args.resume,
        "tabular_exts": sorted(TABULAR_EXTS),
    }
    write_summaries(out_dir, results, case_rows, meta)
    failed = [r for r in results if r["status"] == "failed"]
    print(f"DONE files={len(results)} cases={len(case_rows)} failed={len(failed)}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
