# -*- coding: utf-8 -*-
"""B 岗 · 规则诊断（rule_checks）

四类质量检查（手册 D2：B 开发、D 复核）：
  1. missing_values      缺失值
  2. duplicate_rows      整行重复
  3. type_or_format_error 类型/格式异常（数值型字段混入非数值、日期无法解析、文本首尾空白）
  4. numeric_outlier     数值离群（IQR 1.5 倍规则；仅“可疑”，不自动删除）

每条问题都带 evidence：file / column / row_ids（原始 row_id）/ observed_value，
可以直接回查原始文件的那一行。
"""
from __future__ import annotations

import re
from typing import Any

import numpy as np
import pandas as pd

from .profiler import _py  # 复用 JSON 安全转换

ROW_ID = "row_id"
ISSUE_TYPES = ("missing_values", "duplicate_rows", "type_or_format_error", "numeric_outlier")

_DATE_NAME = re.compile(r"(date|time|日期|时间|dt$)", re.I)
_DATE_VALUE = re.compile(r"^\s*\d{4}[-/年]\d{1,2}[-/月]\d{1,2}")
_NUMERIC_MIN_SHARE = 0.5     # 一列里 ≥50% 能转成数字，其余是“混入的脏值”
_MIN_ROWS_FOR_IQR = 8


def _new_issue(issues: list[dict], issue_type: str, severity: str, description: str,
               file: str, column: str | None, row_ids: list[int],
               observed_value: Any, confidence: float, recommended_action: str,
               extra: dict | None = None) -> None:
    issue = {
        "issue_id": "ISS-%04d" % (len(issues) + 1),
        "issue_type": issue_type,
        "severity": severity,
        "description": description,
        "evidence": {
            "file": file,
            "column": column,
            "row_ids": row_ids,
            "observed_value": _py(observed_value),
        },
        "confidence": confidence,
        "recommended_action": recommended_action,
    }
    if extra:
        issue.update(extra)
    issues.append(issue)


def _is_text(s: pd.Series) -> bool:
    return not (pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s)
                or pd.api.types.is_datetime64_any_dtype(s))


# ------------------------------------------------------------------ 四项检查
def check_missing(df: pd.DataFrame, file: str, issues: list[dict]) -> None:
    data = df.drop(columns=[ROW_ID], errors="ignore")
    n = len(df)
    for col in data.columns:
        mask = data[col].isna()
        k = int(mask.sum())
        if k == 0:
            continue
        rate = k / n if n else 0.0
        severity = "high" if rate >= 0.3 else ("medium" if rate >= 0.05 else "low")
        rids = df.loc[mask, ROW_ID].tolist()
        _new_issue(issues, "missing_values", severity,
                   "字段「%s」有 %d 个缺失值（缺失率 %.2f%%）" % (col, k, rate * 100),
                   file, str(col), rids[:20], None, 1.0,
                   "先核对缺失原因与业务含义；补全前确认该缺失是否可观测，不要把缺失当 0 处理",
                   extra={"missing_count": k, "missing_rate": round(rate, 6)})


def check_duplicates(df: pd.DataFrame, file: str, issues: list[dict]) -> None:
    data = df.drop(columns=[ROW_ID], errors="ignore").astype(str)
    data = data.fillna("")      # pandas 3 的 str dtype 里缺失仍可能是 NA，join 前转成空串
    dup = data.duplicated(keep=False)
    if not dup.any():
        return
    d = df[dup]
    packed = data[dup].agg(" || ".join, axis=1)
    groups = [g[ROW_ID].tolist() for _, g in d.groupby(packed)]
    extra_rows = int(dup.sum()) - len(groups)
    rids = sorted({int(x) for g in groups for x in g})
    _new_issue(issues, "duplicate_rows", "medium",
               "发现 %d 组整行重复，涉及 %d 条记录（多出的重复行 %d 条）"
               % (len(groups), len(rids), max(extra_rows, 0)),
               file, "(整行)", rids[:20],
               {"groups": groups[:10], "duplicate_rows": len(rids)},
               1.0,
               "核对是否为重复录入；保留原始 row_id 与原始文件，仅在实验副本去重",
               extra={"duplicate_groups": len(groups)})


def check_type_and_format(df: pd.DataFrame, file: str, issues: list[dict]) -> None:
    data = df.drop(columns=[ROW_ID], errors="ignore")
    n = len(df)
    for col in data.columns:
        s = data[col]
        if not _is_text(s):
            continue
        raw = s.dropna()
        if raw.empty:
            continue
        # (a) 数值型字段里混入非数值（如 "abc"、"12元"）
        conv = pd.to_numeric(raw, errors="coerce")
        share = float(conv.notna().mean())
        bad = raw.index[conv.isna()]
        if 0 < share < 1 and share >= _NUMERIC_MIN_SHARE and len(bad) < n:
            rids = df.loc[bad, ROW_ID].tolist()
            vals = [str(x)[:40] for x in s.loc[bad].tolist()][:10]
            _new_issue(issues, "type_or_format_error", "medium",
                       "字段「%s」看起来是数值列，但有 %d 个值无法转成数值（例：%s）"
                       % (col, len(rids), ", ".join(vals[:3])),
                       file, str(col), rids[:20], vals, 0.9,
                       "确认这些值是否录入错误或单位混写；人工确认后再决定改正还是排除")
            continue
        # (b) 日期列里无法解析的值
        looks_date = bool(_DATE_NAME.search(str(col)))
        if not looks_date and len(raw):
            sample = raw.astype(str)
            looks_date = float(sample.str.match(_DATE_VALUE).mean()) >= 0.6
        if looks_date:
            parsed = pd.to_datetime(raw, errors="coerce")
            bad_idx = raw.index[parsed.isna()]
            if len(bad_idx):
                rids = df.loc[bad_idx, ROW_ID].tolist()
                vals = [str(x)[:40] for x in s.loc[bad_idx].tolist()][:10]
                _new_issue(issues, "type_or_format_error", "medium",
                           "日期字段「%s」有 %d 个值无法解析为合法日期（例：%s）"
                           % (col, len(rids), ", ".join(vals[:3])),
                           file, str(col), rids[:20], vals, 0.9,
                           "核对原始日期或格式（如 2024-13-40 不存在），人工确认后修正副本")
        # (c) 文本首尾空白（格式不一致）
        st = raw.astype(str)
        ws = st.index[st != st.str.strip()]
        if len(ws):
            rids = df.loc[ws, ROW_ID].tolist()
            vals = [repr(x)[1:-1][:40] for x in s.loc[ws].tolist()][:10]
            _new_issue(issues, "type_or_format_error", "low",
                       "字段「%s」有 %d 个值带首尾空格（例：%s）；分组统计时会被当成不同类别"
                       % (col, len(rids), ", ".join(vals[:3])),
                       file, str(col), rids[:20], vals, 0.8,
                       "确认是否应去除首尾空白并统一大小写（在副本上处理）")


def check_numeric_outliers(df: pd.DataFrame, file: str, issues: list[dict]) -> None:
    data = df.drop(columns=[ROW_ID], errors="ignore")
    for col in data.columns:
        s = data[col]
        if pd.api.types.is_bool_dtype(s):
            continue
        if pd.api.types.is_numeric_dtype(s):
            x = pd.to_numeric(s, errors="coerce")
        elif _is_text(s):
            # 混入少量脏值（如 "abc"）的数值列：按可转换比例判断它仍是数值列
            nonnull = s.dropna()
            if len(nonnull) == 0:
                continue
            share = pd.to_numeric(nonnull, errors="coerce").notna().mean()
            if share < 0.8:
                continue
            x = pd.to_numeric(s, errors="coerce")
        else:
            continue
        v = x.dropna()
        if len(v) < _MIN_ROWS_FOR_IQR:
            continue
        q1, q3 = float(v.quantile(0.25)), float(v.quantile(0.75))
        iqr = q3 - q1
        if iqr <= 0:
            continue
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        mask = (x < lo) | (x > hi)
        if not mask.any():
            continue
        idx = x[mask].abs().sort_values(ascending=False).index[:20]
        rids = df.loc[idx, ROW_ID].tolist()
        vals = [float(x.loc[i]) for i in idx]
        rate = float(mask.sum()) / len(v)
        _new_issue(issues, "numeric_outlier", "medium" if rate < 0.05 else "high",
                   "字段「%s」按 IQR 规则有 %d 个可疑离群值（q1=%.4g, q3=%.4g, 上界=%.4g）"
                   % (col, int(mask.sum()), q1, q3, hi),
                   file, str(col), rids, vals, 0.75,
                   "仅标记为可疑记录，转人工复核；不要直接删除或截断。需核对单位/录入是否出错",
                   extra={"stats": {"q1": round(q1, 6), "q3": round(q3, 6),
                                    "iqr": round(iqr, 6), "lower": round(lo, 6),
                                    "upper": round(hi, 6), "outlier_count": int(mask.sum())}})


# ------------------------------------------------------------------ 总入口
def run_rule_checks(df: pd.DataFrame, profile: dict[str, Any] | None = None,
                    file_name: str | None = None) -> list[dict[str, Any]]:
    """跑四类检查，返回问题清单（list of dict）。

    参数
    ----
    df      : loader.load_table 返回的、带 row_id 的表
    profile : profiler.profile_dataframe 的返回值（可选，取 file 名）
    """
    if ROW_ID not in df.columns:
        raise ValueError("run_rule_checks 需要带 row_id 的表（请先用 loader.load_table 读取）")
    file = file_name or (profile or {}).get("file") or "data"
    issues: list[dict] = []
    check_missing(df, file, issues)
    check_duplicates(df, file, issues)
    check_type_and_format(df, file, issues)
    check_numeric_outliers(df, file, issues)
    return issues


def summarize_issues(issues: list[dict]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for it in issues:
        counts[it["issue_type"]] = counts.get(it["issue_type"], 0) + 1
    return {
        "total": len(issues),
        "by_type": counts,
        "by_severity": {s: sum(1 for i in issues if i.get("severity") == s)
                        for s in ("high", "medium", "low")},
    }


def diagnose(df: pd.DataFrame, file_name: str | None = None) -> dict[str, Any]:
    """便捷入口：一次给出 画像 + 问题清单 + 汇总（B 交给 A/E 的样例格式）。"""
    from .profiler import profile_dataframe

    profile = profile_dataframe(df, file_name or "data")
    issues = run_rule_checks(df, profile)
    return {"profile": profile, "issues": issues,
            "summary": summarize_issues(issues)}


__all__ = ["run_rule_checks", "diagnose", "summarize_issues", "ISSUE_TYPES"]
