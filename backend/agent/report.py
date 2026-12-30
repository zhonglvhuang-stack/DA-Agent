"""从任务快照生成 JSON 和 Markdown 治理报告。"""

import json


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
