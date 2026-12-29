"""上传表格的只读质量检查。证据按字段聚合，保留原始行号示例。"""

from collections import Counter, defaultdict
from dataclasses import replace
from functools import partial
from statistics import quantiles

from agent.tabular import infer_type


def outlier_lines(rows, i):
    """输入记录和列下标，输出超过四分位距围栏的源行号及跳过原因。"""
    data = [(n, float(row[i])) for n, row in rows if row[i]]
    if len(data) < 4:
        return [], "有效数值不足 4 个"
    if len({v for _, v in data}) <= 2:
        return [], "仅有一或两种取值"
    q1, _, q3 = quantiles([v for _, v in data], n=4, method="inclusive")
    if q1 == q3:
        return [], "四分位距为零"
    margin = 1.5 * (q3 - q1)
    return [n for n, v in data if v < q1 - margin or v > q3 + margin], None


def profile(rows, meta):
    """输入原始行和列信息，输出字段级缺失、重复与数值离群摘要。"""
    fields = meta["fields"]
    missing = {k: sum(not row[i] for _, row in rows) for i, k in enumerate(fields)}
    outliers, skipped = {}, {}
    for i, k in enumerate(fields):
        if meta["types"][k] in ("number", "integer"):
            lines, reason = outlier_lines(rows, i)
            if reason:
                skipped[k] = reason
            else:
                outliers[k] = len(lines)
    return {
        "file": meta["filename"],
        "method": "upload",
        "rows": len(rows),
        "fields": fields,
        "sheet": meta["sheet"],
        "sheet_index": meta["sheet_index"],
        "types": meta["types"],
        "missing": missing,
        "duplicates": len(rows) - len({row for _, row in rows}),
        "iqr_outliers": outliers,
        "iqr_skipped": skipped,
    }


def rules(rows, p):
    """输入带行号的原表和画像，输出分组数量与首批证据行。"""
    hits = defaultdict(list)
    seen = set()
    for n, row in rows:
        if row in seen:
            hits[("duplicate", None)].append(n)
        seen.add(row)
        for k, value in zip(p["fields"], row):
            if not value:
                hits[("missing", k)].append(n)
    for i, k in enumerate(p["fields"]):
        if infer_type(row[i] for _, row in rows) in ("number", "integer"):
            hits[("iqr_outlier", k)] = outlier_lines(rows, i)[0]
    return [
        {
            "issue": kind,
            "field": k if k is not None else p["fields"],
            "count": len(lines),
            "evidence": lines[:10],
            "file": p["file"],
        }
        for (kind, k), lines in hits.items()
        if lines
    ]


def verify(context, result, checks):
    """输入控制器原表及执行结果，输出画像数量和证据复算结论。"""
    p, rows = context["profile"], context["rows"]
    expected = {("duplicate", None): p["duplicates"]}
    expected.update({("missing", k): v for k, v in p["missing"].items()})
    expected.update({("iqr_outlier", k): v for k, v in p["iqr_outliers"].items()})
    actual = {
        (i["issue"], None if i["issue"] == "duplicate" else i["field"]): i["count"]
        for i in result["issues"]
    }
    checks = {
        "record_count": len(rows) == p["rows"],
        "totals": actual == {k: v for k, v in expected.items() if v},
        "evidence": result["issues"] == rules(rows, p),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "reason": "核对记录数、各组计数和样例行号",
        "iqr_fields": list(p["iqr_outliers"]),
        "iqr_skipped": p["iqr_skipped"],
    }


def totals(issues):
    """输入分组问题，输出缺失单元格、重复行及离群单元格各自的数量。"""
    counts = Counter()
    for item in issues:
        counts[item["issue"]] += item["count"]
    return dict(counts)


def upload_modules(team, table, info, label_column=None):
    """输入已校验的上传表和通用模块，输出本次任务独享的数据源与规则工具。"""
    records = table.records
    prepare = team.prepare_anomaly
    if label_column:
        # 在画像、规则预检及模型分析之前隔离真值，D 的外层接口只在预测完毕后评分。
        i = info["fields"].index(label_column)
        truth = [int(float(row[i])) for _, row in records]
        records = [(n, row[:i] + row[i + 1 :]) for n, row in records]
        info = {
            **info,
            "fields": [k for k in info["fields"] if k != label_column],
            "types": {k: v for k, v in info["types"].items() if k != label_column},
            "columns": info["columns"] - 1,
            "numeric_columns": [
                k for k in info["numeric_columns"] if k != label_column
            ],
        }

        prepare = partial(team.prepare_anomaly, truth=truth)

    def load(uid):
        """输入数据集编号，输出选表时绑定的记录和元数据。"""
        if uid != info["dataset_id"]:
            raise ValueError("数据集编号不一致")
        return records, info

    return replace(
        team,
        source="upload",
        load_dataset=load,
        profile_dataframe=profile,
        run_rule_checks=rules,
        prepare_anomaly=prepare,
        verify_result=team.verify_result if team.integrated else verify,
    )
