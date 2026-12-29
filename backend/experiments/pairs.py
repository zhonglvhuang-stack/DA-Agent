"""从公开提示中选择字段，按原始取值交叉计数。不使用案例元数据或参考答案。"""

import json
import re
from collections import Counter, defaultdict

from experiments.bridge import read_csv


def summarize(rows, name, fields):
    """输入完整记录与两个列名，输出各取值组合计数、样例行号及原始证据。"""
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in fields)].append(row)
    ordered = sorted(groups.items(), key=lambda item: len(item[1]))
    # 先保留稀有组合。超出上限时显式披露未展示的组合数。
    cells = [
        {
            "values": values,
            "count": len(group),
            "sample_lines": [r["row_id"] for r in group[:3]],
        }
        for values, group in ordered[:40]
    ]
    examples = [
        f"L{r['row_id']}: {r['_raw']}" for _, group in ordered[:40] for r in group[:1]
    ]
    return {
        "file": name,
        "cells": cells,
        "pair_count": len(groups),
        "field": fields,
        "issue": "Check joint distribution of " + " and ".join(fields),
        "evidence": "\n".join(examples),
        "description": f"{name}: {len(rows)} records, {len(groups)} distinct pairs. "
        f"Showing {len(cells)} pairs in column order {fields} with exact counts and sample line numbers. "
        + json.dumps(cells, ensure_ascii=False),
    }


def pair_modules(case):
    """输入有两个明确字段的 CSV 案例，输出通用联列表诊断模块。"""

    from agent.ports import Modules

    csvs = [name for name in case.files if name.lower().endswith(".csv")]
    selected = [name for name in csvs if name in case.hint] or csvs
    if len(selected) != 1:
        raise ValueError("需要唯一的 CSV")
    name = selected[0]
    path = case.files[name]

    def load(case_id):
        """输入编号，输出全表行与公开字段信息。"""
        if case_id != case.case_id:
            raise ValueError("案例不一致")
        rows = list(read_csv(path))
        fields = [
            k
            for k in rows[0]
            if k not in ("row_id", "_raw")
            and re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", case.hint)
        ]
        if len(fields) != 2:
            raise ValueError("公开提示需明确指定两个列名")
        return rows, {"file": name, "fields": fields}

    def profile(rows, meta):
        """输入数据与列名，输出交叉统计作为待判断证据。"""
        issue = summarize(rows, name, meta["fields"])
        return {
            **meta,
            "method": "pairs",
            "rows": len(rows),
            "issues": [issue],
            "distribution": issue["cells"],
        }

    def rules(rows, profile):
        """输入工作副本与画像，输出重新计算的双列统计。"""
        return [summarize(rows, name, profile["fields"])]

    def verify(context, result, checks):
        """输入工具结果，输出原始记录、分组总量、证据一致性校验。"""
        raw, meta = load(case.case_id)
        freq = Counter(tuple(r[k] for k in meta["fields"]) for r in raw)
        issue = result["issues"][0]
        cells = issue["cells"]
        flags = {
            "source": raw == context["rows"],
            "counts": len(cells) == min(len(freq), 40)
            and all(freq[tuple(x["values"])] == x["count"] for x in cells),
            "evidence": issue == summarize(raw, name, meta["fields"]),
        }
        return {
            "checks": flags,
            "passed": all(flags.values()),
            "continue": False,
            "reason": "验证统计和引用，语义判断由模型给出。",
        }

    def report(state):
        """输入任务快照，输出报告。"""
        doc = ["# 双列一致性诊断报告", state["task_id"], state["message"]]
        if state["status"] == "succeeded":
            doc.extend(
                [state["request"]["goal"], f"扫描记录数 {state['profile']['rows']}"]
            )
            doc.extend(c["hypothesis"] for c in state["candidate_issues"])
            doc.extend(
                ["## 核验后的统计", "| 取值组合 | 数量 | 样例行号 |", "|---|---:|---|"]
            )
            for cell in state["result"]["issues"][0]["cells"]:
                doc.append(
                    "| "
                    + " / ".join(cell["values"])
                    + " | "
                    + str(cell["count"])
                    + " | "
                    + str(cell["sample_lines"])
                    + " |"
                )
            exp = state["explanation"]
            doc.extend(
                [
                    "## 治理结论",
                    exp.get("interpretation", exp["summary"]),
                    exp.get("recommendation", ""),
                ]
            )
        return {
            "json": json.dumps(state, ensure_ascii=False),
            "md": "\n\n".join(doc[:5]) + "\n\n" + "\n".join(doc[5:]),
        }

    def unsupported(*args):
        """输入非诊断调用，输出拒绝异常。"""
        raise ValueError("只支持诊断")

    return Modules(
        lambda: [case.case_id],
        load,
        profile,
        rules,
        unsupported,
        unsupported,
        unsupported,
        unsupported,
        verify,
        report,
        source="benchmark",
    )
