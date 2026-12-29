# -*- coding: utf-8 -*-
"""B 岗 · 数据画像（profiler）

输出 profile.json 的内容：文件信息、行列数、逐列类型与缺失率、重复行、
数值分布（min/q1/median/q3/max/mean/std）等。全部统计都由 pandas 精确计算，
不经过大模型。
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

ROW_ID = "row_id"
PROFILE_VERSION = "1.0"


# ------------------------------------------------------------------ 工具
def _py(v: Any) -> Any:
    """把 numpy 标量 / NaN 变成可 JSON 序列化的 Python 值。"""
    if v is None:
        return None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        f = float(v)
        return None if (math.isnan(f) or math.isinf(f)) else round(f, 6)
    if isinstance(v, (np.bool_, bool)):
        return bool(v)
    if isinstance(v, (pd.Timestamp, datetime)):
        return v.isoformat()
    if isinstance(v, (np.ndarray, list, tuple)):
        return [_py(x) for x in v]
    return v


def _kind(s: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(s):
        return "boolean"
    if pd.api.types.is_numeric_dtype(s):
        return "numeric"
    if pd.api.types.is_datetime64_any_dtype(s):
        return "datetime"
    return "text"


def _examples(s: pd.Series, n: int = 3) -> list[Any]:
    vals = s.dropna()
    out = []
    for v in vals.head(n).tolist():
        if isinstance(v, str):
            out.append(v[:60])
        else:
            out.append(_py(v))
    return out


def _to_hashable(v: Any) -> Any:
    """把 list/dict/set/ndarray 这类不可哈希的嵌套值转成稳定字符串，供计数/判重。"""
    if isinstance(v, (np.ndarray, pd.Series)):
        v = v.tolist()
    if isinstance(v, (list, dict, set, tuple)):
        try:
            return json.dumps(v, ensure_ascii=False, sort_keys=True, default=str)
        except Exception:  # noqa: BLE001
            return repr(v)
    return v


def _hashable_series(s: pd.Series) -> pd.Series:
    """只在列内确实存在嵌套值时才转换；普通字符串/数值列原样返回。"""
    if s.dtype == object:
        non_null = s.dropna()
        if len(non_null) and non_null.map(
                lambda v: isinstance(v, (list, dict, set, tuple, np.ndarray, pd.Series))).any():
            return s.map(_to_hashable)
    return s


def _numeric_stats(s: pd.Series) -> dict[str, Any]:
    x = pd.to_numeric(s, errors="coerce").dropna()
    if x.empty:
        return {}
    q = x.quantile([0.25, 0.5, 0.75])
    return {
        "count": int(x.count()),
        "min": _py(x.min()), "q1": _py(q.loc[0.25]), "median": _py(q.loc[0.5]),
        "q3": _py(q.loc[0.75]), "max": _py(x.max()),
        "mean": _py(x.mean()), "std": _py(x.std(ddof=1)) if len(x) > 1 else None,
    }


# ------------------------------------------------------------------ 核心接口
def profile_dataframe(df: pd.DataFrame, file_name: str = "data",
                      case_id: str | None = None) -> dict[str, Any]:
    """对一张表生成画像 dict（可直接写 profile.json）。"""
    if ROW_ID not in df.columns:
        raise ValueError("profile_dataframe 需要带 row_id 的表（请先用 loader.load_table 读取）")
    data = df.drop(columns=[ROW_ID])
    # 重复列名（JSON 展开/Parquet 嵌套时常见）会让 data[col] 返回 DataFrame；
    # 这里给重复列追加 __2/__3 后缀，保证每列都是 Series。
    renamed_duplicate_columns: list[dict[str, str]] = []
    seen_cols: dict[str, int] = {}
    disambiguated: list[str] = []
    for col in data.columns:
        base = str(col)
        seen_cols[base] = seen_cols.get(base, 0) + 1
        if seen_cols[base] == 1:
            disambiguated.append(base)
        else:
            new = f"{base}__{seen_cols[base]}"
            while new in seen_cols:
                seen_cols[base] += 1
                new = f"{base}__{seen_cols[base]}"
            seen_cols[new] = 1
            disambiguated.append(new)
            renamed_duplicate_columns.append({"original": base, "renamed": new})
    data.columns = disambiguated
    n_rows, n_cols = len(df), len(data.columns)

    columns: list[dict[str, Any]] = []
    missing_summary: dict[str, dict[str, Any]] = {}
    numeric_summary: dict[str, dict[str, Any]] = {}

    for col in data.columns:
        s = data[col]
        h = _hashable_series(s)
        kind = _kind(s)
        null_count = int(s.isna().sum())
        null_rate = round(null_count / n_rows, 6) if n_rows else 0.0
        entry: dict[str, Any] = {
            "name": str(col),
            "kind": kind,
            "dtype": str(s.dtype),
            "non_null": int(s.notna().sum()),
            "null_count": null_count,
            "null_rate": null_rate,
            "unique_count": int(h.nunique(dropna=True)),
            "example_values": _examples(s),
        }
        if kind == "numeric":
            st = _numeric_stats(s)
            entry.update({"min": st.get("min"), "max": st.get("max"),
                          "mean": st.get("mean"), "std": st.get("std")})
            numeric_summary[str(col)] = st
        elif kind == "text":
            lens = s.dropna().astype(str).str.len()
            if len(lens):
                entry["text_len_min"] = int(lens.min())
                entry["text_len_max"] = int(lens.max())
            vc = s.dropna().astype(str).value_counts().head(3)
            entry["top_values"] = [{"value": k[:40], "count": int(v)} for k, v in vc.items()]
        columns.append(entry)
        if null_count:
            missing_summary[str(col)] = {
                "null_count": null_count,
                "null_rate": null_rate,
                "row_ids_sample": df.loc[s.isna(), ROW_ID].head(20).tolist(),
            }

    # JSON 里的 list/dict 字段不可哈希，判重前做同样的稳定字符串化
    data_cmp = data.copy()
    for col in data_cmp.columns:
        data_cmp[col] = _hashable_series(data_cmp[col])
    dup_mask = data_cmp.duplicated(keep=False)
    dup_rows = int(dup_mask.sum())
    dup_groups: list[list[int]] = []
    if dup_rows:
        tmp = data_cmp.loc[dup_mask].copy()
        tmp[ROW_ID] = df.loc[dup_mask, ROW_ID]
        for _, g in tmp.groupby(list(data_cmp.columns), dropna=False):
            dup_groups.append(g[ROW_ID].tolist())
        dup_groups = dup_groups[:50]

    profile: dict[str, Any] = {
        "profile_version": PROFILE_VERSION,
        "case_id": case_id,
        "file": file_name,
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "row_count": int(n_rows),
        "column_count": int(n_cols),
        "missing_cells": int(data.isna().sum().sum()),
        "columns": columns,
        "missing_summary": missing_summary,
        "duplicate_summary": {
            "duplicate_rows": dup_rows,
            "duplicate_groups": len(dup_groups),
            "row_ids": df.loc[dup_mask, ROW_ID].tolist()[:50],
            "groups": dup_groups,
        },
        "numeric_summary": numeric_summary,
    }
    if renamed_duplicate_columns:
        profile["renamed_duplicate_columns"] = renamed_duplicate_columns
    return profile


def profile_to_json(profile: dict[str, Any], path: str | None = None) -> str:
    """序列化（ensure_ascii=False）；给 path 就写文件。"""
    text = json.dumps(profile, ensure_ascii=False, indent=2)
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return text


__all__ = ["profile_dataframe", "profile_to_json", "PROFILE_VERSION"]
