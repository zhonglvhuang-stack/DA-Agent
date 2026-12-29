"""B/C/D/E 的合成数据示例。模拟返回值只说明接口已连通。"""

import csv
import json
import math
import random
from collections import Counter
from pathlib import Path
from statistics import quantiles

from agent.ports import Modules
from agent.trace import note

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def list_cases():
    """输入：无。输出：可公开的案例清单，不含服务器路径。"""
    with (FIXTURES / "cases.csv").open(encoding="utf-8") as stream:
        cases = []
        for item in csv.DictReader(stream):
            modes = item["modes"].split("|")
            cases.append(
                {
                    "case_id": item["case_id"],
                    "name": item["name"],
                    "source": item["source"],
                    "modes": modes,
                    "reason": "" if len(modes) == 3 else "含文本或原始空值，仅供诊断",
                }
            )
        return cases


def load_dataset(case_id):
    """输入：已登记编号。输出：行记录副本与文件元信息。"""
    with (FIXTURES / "cases.csv").open(encoding="utf-8") as stream:
        entry = next(
            item for item in csv.DictReader(stream) if item["case_id"] == case_id
        )
    path = (FIXTURES / entry["file"]).resolve()
    if path.parent != FIXTURES:
        raise ValueError("文件超出样例目录")
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream)), {
            "file": path.name,
            "source": entry["source"],
        }


def outlier_counts(rows, fields):
    """输入：原始行和字段。输出：数值列超出四分位距围栏的数量，不给出原值或异常定论。"""
    counts = {}
    for field in fields:
        try:
            values = [float(row[field]) for row in rows if row[field]]
        except (ValueError, TypeError):
            continue
        if len(values) < 4:
            continue
        q1, _, q3 = quantiles(values, n=4, method="inclusive")
        margin = 1.5 * (q3 - q1)
        counts[field] = sum(x < q1 - margin or x > q3 + margin for x in values)
    return counts


def profile_dataframe(rows, meta):
    """输入：行记录与文件信息。输出：不含原始行内容的字段统计。"""
    # row_id 用来追溯原始行，不参与判重，否则相同记录也会被当成不同记录。
    fields = [key for key in rows[0] if key != "row_id"]
    counts = Counter(tuple(row[key] for key in fields) for row in rows)
    return {
        "file": meta["file"],
        "rows": len(rows),
        "fields": fields,
        "missing": {k: sum(not row[k] for row in rows) for k in fields},
        "duplicates": len(rows) - len(counts),
        "iqr_outliers": outlier_counts(rows, fields),
    }


def run_rule_checks(rows, profile):
    """输入：测试行与画像。输出：带文件、字段和行号的缺失及重复证据。"""
    # issues 保存带证据的问题，seen 保存已经出现过的行内容，供下一行判重。
    issues, seen = [], set()
    for row in rows:
        values = tuple(row[k] for k in profile["fields"])
        note(
            "规则检查 · " + row["row_id"],
            "逐字段找空值，去掉行号后与已出现的整行比较。",
            values=values,
            missing=[k for k in profile["fields"] if not row[k]],
            duplicate=values in seen,
        )
        for field in profile["fields"]:
            if not row[field]:
                issues.append(
                    {
                        "issue": "missing",
                        "field": field,
                        "file": profile["file"],
                        "evidence": row["row_id"],
                        "description": "该字段为空",
                    }
                )
        if values in seen:
            issues.append(
                {
                    "issue": "duplicate",
                    "field": profile["fields"],
                    "file": profile["file"],
                    "evidence": row["row_id"],
                    "description": "除行标识外，字段与前一条已见记录相同",
                }
            )
        seen.add(values)
    return issues


def prepare_completion(rows, profile, params):
    """输入：数值记录和遮蔽参数。输出：仅含可见值的副本、可见掩码。"""
    values = [[float(row[k]) for k in ("x", "y")] for row in rows]
    total = len(values) * 2
    # hidden 是被遮蔽单元格的一维位置列表。相同 seed 可以复现同一组位置。
    hidden = random.Random(params["seed"]).sample(
        range(total), round(total * params["missing_rate"])
    )
    for index in hidden:
        values[index // 2][index % 2] = None
    return values, [[x is not None for x in row] for row in values]


def run_completion(masked, mask, params):
    """输入：遮蔽副本、可见掩码和参数。输出：以零代填的演示预测与检查项，无实验指标。"""
    # prediction 只用于验证接口和流程，隐藏位置用零占位，不代表真实算法预测。
    prediction = [
        [v if visible else 0.0 for v, visible in zip(row, flags)]
        for row, flags in zip(masked, mask)
    ]
    return {
        "prediction": prediction,
        "checks": {"shape": len(prediction) == len(masked)},
        "source": "mock",
        "metrics": None,
    }


def prepare_anomaly(rows, profile, params):
    """输入：数值记录。输出：特征副本与原始行标识，不提供标签。"""
    return [[float(r["x"]), float(r["y"])] for r in rows], [r["row_id"] for r in rows]


def run_anomaly(features, row_ids, params):
    """输入：特征、行标识和固定参数。输出：模拟分数、标签、阈值与行映射。"""
    if (
        not features
        or len(features) != len(row_ids)
        or len(set(row_ids)) != len(row_ids)
    ):
        raise ValueError("异常检测输入与行标识不匹配")
    if not features[0] or any(
        len(row) != len(features[0])
        or any(type(x) not in (int, float) or not math.isfinite(x) for x in row)
        for row in features
    ):
        raise ValueError("异常特征含空值、非有限值或列数不一致")
    scores = [0.99 if row[0] > 100 else 0.05 for row in features]
    return {
        "scores": scores,
        "labels": [int(s > 0.9) for s in scores],
        "threshold": 0.9,
        "row_ids": row_ids,
        "metrics": None,
        "source": "mock",
    }


def verify_result(context, result, checks):
    """输入：任务上下文、工具输出和专项检查。输出：D 的模拟验证结论。"""
    checks = dict(checks)
    rows = context["rows"]
    if context["tool"] == "run_anomaly":
        note(
            "验证行映射和长度",
            "原始行号必须逐项匹配，分数及标签数量必须等于原始行数。",
            expected_ids=[r["row_id"] for r in rows],
            actual_ids=result["row_ids"],
            scores=len(result["scores"]),
            labels=len(result["labels"]),
        )
        checks["mapping"] = result["row_ids"] == [r["row_id"] for r in rows]
        checks["length"] = len(rows) == len(result["scores"]) == len(result["labels"])
    elif context["tool"] == "run_completion":
        note(
            "验证补全矩阵",
            "行数须等于原始行数，每行须有两列。",
            expected_rows=len(rows),
            actual_rows=len(result["prediction"]),
            widths=[len(row) for row in result["prediction"]],
        )
        checks["shape"] = len(rows) == len(result["prediction"]) and all(
            len(row) == 2 for row in result["prediction"]
        )
    else:
        note(
            "验证问题证据",
            "每条问题都要有非空 evidence。",
            missing_evidence=[
                i for i, item in enumerate(result["issues"]) if not item.get("evidence")
            ],
            total=len(result["issues"]),
        )
        checks["evidence"] = all(i.get("evidence") for i in result["issues"])
    passed = bool(checks) and all(v is True for v in checks.values())
    return {
        "passed": passed,
        "checks": checks,
        "reason": "模拟检查通过" if passed else "模拟结果不一致",
    }


def render_report(record):
    """输入：可公开的任务快照。输出：同源 JSON 和 Markdown 文本。"""
    content = json.dumps(record, ensure_ascii=False, indent=2)
    # 摘要和模型意见分开展示，逐项证据仍保留在下方 JSON 中。
    sections = []
    if record.get("candidate_issues"):
        sections.append("## 画像提出的候选问题（待确认）")
        for item in record["candidate_issues"]:
            fact = item["evidence"]
            detail = fact.get("evidence", f"计数 {fact.get('count')}")
            evidence = f"{fact.get('file')} · {fact.get('field')} · {detail}"
            sections.append("    依据　" + " ".join(evidence.splitlines()))
            sections.append(
                f"    {item['evidence_id']}  "
                + " ".join(item["hypothesis"].splitlines())
            )
            sections.append(
                "    核查建议　" + " ".join(item["suggestion"].splitlines())
            )
    if explanation := record.get("explanation"):
        sections.extend(["## 已验证结果", explanation["summary"]])
        if explanation.get("interpretation"):
            sections.extend(
                [
                    "### 详细解读与建议",
                    "    " + " ".join(explanation["interpretation"].splitlines()),
                    "    " + " ".join(explanation["recommendation"].splitlines()),
                ]
            )
        if explanation.get("warning"):
            sections.append(explanation["warning"])
    detail = "\n\n".join(sections)
    if record.get("source") in ("upload", "integrated"):
        default_heading = (
            "数据质量诊断报告"
            if record["source"] == "upload"
            else "数据治理报告（联调）"
        )
        heading = {"completion": "缺失值补全报告", "anomaly": "异常检测报告"}.get(
            record["request"]["mode"], default_heading
        )
        if record.get("status") != "succeeded":
            heading = "待复核诊断说明"
        md = (
            f"# {heading}\n\n任务 {record['task_id']} · {record['status']}\n\n"
            f"{record['message']}\n\n{detail}\n\n## 任务明细\n\n~~~json\n{content}\n~~~\n"
        )
        return {"json": content, "md": md}
    md = (
        f"# 数据治理报告（联调）\n\n任务 {record['task_id']} · {record['status']}\n\n"
        f"{record['message']}\n\n当前含模拟数据，不能用于正式评测。\n\n"
        f"{detail}\n\n## 任务明细\n\n~~~json\n{content}\n~~~\n"
    )
    return {"json": content, "md": md}


# TEAM 把 B、C、D、E 的模拟函数组合成一个对象，供工作流通过 team.xxx 调用。
TEAM = Modules(
    list_cases,
    load_dataset,
    profile_dataframe,
    run_rule_checks,
    prepare_completion,
    run_completion,
    prepare_anomaly,
    run_anomaly,
    verify_result,
    render_report,
)
