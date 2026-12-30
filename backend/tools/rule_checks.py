"""B 岗四类只读诊断。保留 B 的问题类别和建议，直接输出 A/D 使用的分组证据。"""

import re

import numpy as np
import pandas as pd

from agent.tabular import reserved_role
from tools.loader import ROW_ID, data_frame

_DATE_NAME = re.compile(
    r"(?:^|[_\s])(?:dt|date|time|datetime|timestamp)$|日期|时间|[a-z](?:Date|Time)$"
)
_DATE_VALUE = re.compile(r"^\d{4}[-/年]\d{1,2}[-/月]\d{1,2}")
_NUMERIC_MIN_SHARE = 0.5
_MIN_ROWS_FOR_IQR = 4  # 与 A 已交付的小样本诊断一致
ISSUE_TYPES = {
    "missing": "missing_values",
    "duplicate": "duplicate_rows",
    "type_or_format_error": "type_or_format_error",
    "iqr_outlier": "numeric_outlier",
}


def duplicate_masks(data):
    """输入原表，输出多出的重复行、所有涉及重复的行和实际比较的字段。"""
    fields = [k for k in data if k != ROW_ID] or list(data)
    return data.duplicated(fields), data.duplicated(fields, keep=False), fields


def check_type_and_format(data, types, padding, limit=10):
    """输入去空格的表、列类型及清理前的定位信息，输出各格式规则的独立命中。"""
    findings = []
    for col in data:
        if col in padding:
            findings.append(
                dict(
                    field=col,
                    rule="whitespace",
                    description="非空值含首尾空白",
                    **padding[col],
                )
            )
        if types[col] != "text" or reserved_role(col) in ("identifier", "label"):
            continue
        raw = data[col].dropna()
        if raw.empty:
            continue
        date_like = (
            _DATE_NAME.search(col)
            or _DATE_NAME.search(col.lower())
            or raw.str.match(_DATE_VALUE).mean() >= 0.6
        )
        if date_like:
            parsed = pd.to_datetime(
                raw.str.replace("年", "-").str.replace("月", "-").str.rstrip("日"),
                format="mixed",
                errors="coerce",
            )
            bad = raw.index[parsed.isna()]
            rule, description = "invalid_date", "日期无法解析"
        else:
            numeric = pd.to_numeric(raw, errors="coerce").replace(
                [np.inf, -np.inf], np.nan
            )
            share = numeric.notna().mean()
            if not _NUMERIC_MIN_SHARE <= share < 1:
                continue
            bad = raw.index[numeric.isna()]
            rule, description = "mixed_numeric", "疑似数值列混入非数值"
            if raw.loc[bad].str.fullmatch(r"\d+\s*\+").all():
                description = "含数字加号形式的分档值，可能表示数量下限，需核对业务定义"
        if len(bad):
            findings.append(
                {
                    "field": col,
                    "rule": rule,
                    "description": description,
                    "count": len(bad),
                    "evidence": bad[:limit].tolist(),
                }
            )
    return findings


def check_numeric_outliers(data, types, limit=10):
    """输入字段及类型，输出 IQR 适用列的计数、围栏、行号样例和跳过原因。"""
    results, skipped = {}, {}
    for col in data:
        if reserved_role(col) in ("identifier", "label", "time", "calendar"):
            continue
        if types[col] in ("integer", "number"):
            x = data[col].dropna().astype(float)
        elif types[col] == "text":
            raw = data[col].dropna()
            x = (
                pd.to_numeric(raw, errors="coerce")
                .replace([np.inf, -np.inf], np.nan)
                .dropna()
            )
            # B 对混合列要求至少八成有效数值。纯数字文本中的前导零可能是编码。
            if not len(raw) or not 0.8 <= len(x) / len(raw) < 1:
                continue
        else:
            continue
        if len(x) < _MIN_ROWS_FOR_IQR:
            skipped[col] = "有效数值不足 4 个"
            continue
        if x.nunique() <= 2:
            skipped[col] = "仅有一或两种取值"
            continue
        q1, q3 = map(float, x.quantile([0.25, 0.75]))
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        if not np.isfinite([lo, hi]).all():
            skipped[col] = "数值范围过大"
            continue
        if iqr <= 0:
            skipped[col] = "四分位距为零"
            continue
        mask = (x < lo) | (x > hi)
        results[col] = {
            "count": int(mask.sum()),
            "evidence": x.index[mask][:limit].tolist(),
            "severity": "medium" if mask.mean() < 0.05 else "high",
            "stats": {"q1": q1, "q3": q3, "iqr": iqr, "lower": lo, "upper": hi},
        }
    return results, skipped


def run_rule_checks(rows, profile, *, limit=10):
    """输入 A 的原始行和画像，输出可复算的 B 规则分组，不携带原始单元格。"""
    data, types = data_frame(rows, profile)
    issues = []

    def add(kind, field, count, evidence, severity, description, action, **detail):
        """输入规则事实、建议及聚合统计，输出一条 A/D 兼容的有界证据。"""
        issues.append(
            dict(
                issue_id=f"ISS-{len(issues) + 1:04d}",
                issue=kind,
                issue_type=ISSUE_TYPES[kind],
                field=field,
                file=profile["file"],
                count=count,
                evidence=evidence,
                severity=severity,
                description=description,
                recommended_action=action,
                **detail,
            )
        )

    for col in data:
        mask = data[col].isna()
        count = int(mask.sum())
        if count:
            rate = count / len(data)
            severity = "high" if rate >= 0.3 else ("medium" if rate >= 0.05 else "low")
            add(
                "missing",
                col,
                count,
                data.index[mask][:limit].tolist(),
                severity,
                "字段存在缺失值",
                "核对缺失原因，补全前确认业务含义。",
                missing_rate=round(rate, 6),
            )

    extras, involved, fields = duplicate_masks(data)
    if extras.any():
        add(
            "duplicate",
            fields,
            int(extras.sum()),
            data.index[extras][:limit].tolist(),
            "medium",
            "除行标识外内容重复",
            "核对是否重复录入，保留源文件。",
            duplicate_rows=int(involved.sum()),
            duplicate_groups=int(involved.sum() - extras.sum()),
        )
    for item in check_type_and_format(data, types, profile["padding"], limit):
        add(
            "type_or_format_error",
            item["field"],
            item["count"],
            item["evidence"],
            "low" if item["rule"] == "whitespace" else "medium",
            item["description"],
            "核对数据类型和录入格式，在副本上修正。",
            rule=item["rule"],
        )
    outliers, _ = check_numeric_outliers(data, types, limit)
    for col, item in outliers.items():
        if item["count"]:
            add(
                "iqr_outlier",
                col,
                item["count"],
                item["evidence"],
                item["severity"],
                "超出 1.5 倍四分位距围栏",
                "复核单位与业务范围，不直接删除。",
                stats=item["stats"],
            )
    return issues
