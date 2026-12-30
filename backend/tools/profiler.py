"""B 岗 · 数据画像（profiler）

输出 profile.json 的内容：文件信息、行列数、逐列类型与缺失率、重复行、
数值分布（min/q1/median/q3/max/mean/std）等。全部统计都由 pandas 精确计算，
不经过大模型。
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from tools.loader import data_frame
from tools.rule_checks import (
    check_numeric_outliers,
    check_type_and_format,
    duplicate_masks,
)

PROFILE_VERSION = "1.0"


# ------------------------------------------------------------------ 工具
def _py(v: Any) -> Any:
    """输入 numpy 标量或 NaN，输出可 JSON 序列化的 Python 值。"""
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


def _numeric_stats(s: pd.Series) -> dict[str, Any]:
    """输入已确认的数值列，输出 B 的分位数和描述统计。"""
    x = s.dropna().astype(float)
    if x.empty:
        return {}
    q = x.quantile([0.25, 0.5, 0.75])
    return {
        "count": int(x.count()),
        "min": _py(x.min()),
        "q1": _py(q.loc[0.25]),
        "median": _py(q.loc[0.5]),
        "q3": _py(q.loc[0.75]),
        "max": _py(x.max()),
        "mean": _py(x.mean()),
        "std": _py(x.std(ddof=1)) if len(x) > 1 else None,
    }


def profile_dataframe(rows, meta):
    """输入预置或上传数据和元数据，输出 A 的画像字段以及 B 的详细列统计。"""
    data, types = data_frame(rows, meta)
    n_rows, n_cols = data.shape
    columns, missing, missing_summary, numeric_summary = [], {}, {}, {}
    for col in data:
        s = data[col]
        kind = types[col]
        null_count = int(s.isna().sum())
        null_rate = round(null_count / n_rows, 6) if n_rows else 0.0
        missing[col] = null_count
        entry = {
            "name": col,
            "kind": "numeric" if kind in ("number", "integer") else kind,
            "dtype": kind,
            "non_null": n_rows - null_count,
            "null_count": null_count,
            "null_rate": null_rate,
            "unique_count": int(s.nunique(dropna=True)),
        }
        if entry["kind"] == "numeric":
            st = _numeric_stats(s)
            entry.update({k: st.get(k) for k in ("min", "max", "mean", "std")})
            numeric_summary[col] = st
        elif kind == "text":
            lens = s.dropna().str.len()
            if len(lens):
                entry["text_len_min"] = int(lens.min())
                entry["text_len_max"] = int(lens.max())
        columns.append(entry)
        if null_count:
            missing_summary[col] = {
                "null_count": null_count,
                "null_rate": null_rate,
                "row_ids_sample": data.index[s.isna()][:10].tolist(),
            }

    extras, involved, _ = duplicate_masks(data)
    padding = meta.get("padding", {})
    formats = check_type_and_format(data, types, padding)
    outliers, skipped = check_numeric_outliers(data, types)
    # 只将统计和行号交给 A，禁止将样例值、频繁文本和异常原值带入模型或报告。
    return {
        "source": "B",
        "profile_version": PROFILE_VERSION,
        "file": meta.get("filename") or meta["file"],
        "method": "upload" if meta.get("dataset_id") else "preset",
        "sheet": meta.get("sheet"),
        "sheet_index": meta.get("sheet_index"),
        "rows": n_rows,
        "fields": list(data.columns),
        "types": types,
        "missing": missing,
        "duplicates": int(extras.sum()),
        "iqr_outliers": {k: v["count"] for k, v in outliers.items()},
        "iqr_skipped": skipped,
        "padding": padding,
        "format_checks": [
            {k: v for k, v in hit.items() if k != "evidence"} for hit in formats
        ],
        "row_count": n_rows,
        "column_count": n_cols,
        "columns": columns,
        "missing_cells": sum(missing.values()),
        "missing_summary": missing_summary,
        "duplicate_summary": {
            "duplicate_rows": int(involved.sum()),
            "duplicate_groups": int(involved.sum() - extras.sum()),
            "row_ids": data.index[involved][:10].tolist(),
        },
        "numeric_summary": numeric_summary,
    }
