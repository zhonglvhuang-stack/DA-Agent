"""E's renderer for A's Modules.render_report(record). No database or file writes."""
from __future__ import annotations

import html
import json
import re
from typing import Any

from .algorithms import algorithm_result, confirmed, require, select

_PRIVATE = re.compile(
    r"api.?key|password|secret|authorization|token|prompt|reference.?answer|gold.?answer|"
    r"^(raw|content|headers|attempts|trace|logs?|original_rows|source_rows|preview|"
    r"processed_data|ground_truth|true_labels|y_true|evaluation_mask|evaluator|benchmark_summary)$", re.I)
_CREDENTIAL = re.compile(r"sk-[\w-]{8,}|bearer\s+\S+|(?:api.?key|password|token|secret|authorization|"
                         r"""reference.?answer|prompt|参考答案|原始提示词)\s*['"]?\s*[:=：]""", re.I)
_DETECTION = re.compile(r"\b(?:precision|recall|f1(?:[-_ ]?score)?|accuracy|auc)\b|精确率|查准率|召回率|查全率|准确率", re.I)
_MODE = {"diagnose": "质量诊断", "completion": "缺失补全", "anomaly": "异常检测"}
_PARAMS = "seed missing_rate rank random_state n_iter_max method contamination threshold numeric_columns label_column"
_ISSUE = ("issue_id issue_type issue type rule file field column severity description count confidence "
          "recommended_action recommendation suggestion reason evidence row_id row_ids source_lines "
          "missing_count missing_rate duplicate_groups stats basis")
_EVIDENCE = ("file field column row_id row_ids source_lines description basis count issue rule "
             "lower upper q1 q3 iqr outlier_count duplicate_groups")


def _clean(value, truth):
    if isinstance(value, dict):
        return {k: _clean(v, truth) for k, v in value.items()
                if isinstance(k, str) and not _PRIVATE.search(k) and not _CREDENTIAL.search(k)
                and (truth or not _DETECTION.fullmatch(k))}
    if isinstance(value, list):
        return [_clean(item, truth) for item in value]
    if isinstance(value, str):
        if _CREDENTIAL.search(value):
            return "［敏感内容已隐藏］"
        if not truth and _DETECTION.search(value) and re.search(r"\d", value):
            return "［缺少真值，效果指标已隐藏］"
    return value


def _evidence(value):
    if isinstance(value, list):
        return [_evidence(v) for v in value]
    if isinstance(value, dict):
        return {k: _evidence(v) for k, v in select(value, _EVIDENCE).items()}
    return value


def _issues(items, source, filename=None):
    require(isinstance(items, list), "问题清单格式无效")
    result = []
    for raw in items:
        require(isinstance(raw, dict), "问题条目格式无效")
        item = select(raw, _ISSUE)
        lines = raw.get("evidence")
        if (source == "upload" and raw.get("file") and (not filename or raw["file"] == filename)
                and raw.get("issue", raw.get("issue_type")) in ("missing", "duplicate", "iqr_outlier", "type_or_format_error")
                and not any(raw.get(k) is not None for k in ("row_id", "row_ids", "source_row_id", "source_row_ids",
                                                           "location", "locations", "source_lines", "line", "line_number",
                                                           "row", "row_number", "row_index"))
                and isinstance(lines, list) and lines and all(type(n) is int and 0 < n < 2**53 for n in lines)):
            item["source_lines"] = list(dict.fromkeys(lines))
        for field, value in item.items():
            if isinstance(value, (list, dict)):
                item[field] = _evidence(value)
        result.append(item)
    return result


def _snapshot(record):
    status = record.get("status")
    require(status in ("succeeded", "needs_review"), "仅支持已完成任务或待复核诊断说明")
    require(isinstance(record.get("task_id"), str) and record["task_id"].strip(), "缺少任务编号")
    request = record.get("request")
    require(isinstance(request, dict) and request.get("mode") in _MODE, "缺少任务请求或模式")
    require(bool(request.get("case_id")) != bool(request.get("dataset_id")), "必须有且仅有一个任务来源")
    if request.get("sheet_index") is not None:
        require(request.get("dataset_id") and type(request["sheet_index"]) is int
                and request["sheet_index"] >= 0, "工作表编号无效")
    for field in ("case_id", "dataset_id", "sheet_index"):
        if record.get(field) is not None:
            require(record[field] == request.get(field), "报告来源不一致")
    out = select(record, "task_id source planner_source status message")
    out["request"] = select(request, "case_id dataset_id sheet_index mode goal")
    filename = (record.get("profile") or {}).get("file")
    out["issues"] = _issues(record.get("issues", []), record.get("source"), filename)
    if status == "needs_review":
        # A removes unverified outputs first. Enforce the same limit for direct callers.
        return _clean(out, False)
    require(record.get("verified", True) is True and not record.get("needs_review")
            and record.get("verification_status") not in ("failed", "rejected", "needs_review"), "任务未通过验证")
    out.update(select(record, "stage model_id"))
    out["request"]["params"] = select(request.get("params") or {}, _PARAMS)
    profile = record.get("profile") or {}
    for key in ("case_id", "dataset_id", "sheet_index"):
        if profile.get(key) is not None:
            require(profile[key] == request.get(key), "画像来源与任务不一致")
    if profile:
        out["profile"] = select(profile, "file rows row_count column_count fields missing_cells "
                                         "missing duplicates duplicate_summary sheet sheet_index")
        if isinstance(profile.get("columns"), list):
            out["profile"]["columns"] = [select(c, "name kind dtype non_null null_count null_rate unique_count")
                                         for c in profile["columns"] if isinstance(c, dict)]
        if isinstance(profile.get("duplicate_summary"), dict):
            out["profile"]["duplicate_summary"] = select(profile["duplicate_summary"], "duplicate_rows duplicate_groups")
        if not isinstance(out["profile"].get("rows"), int):
            out["profile"].pop("rows", None)
    out["candidate_issues"] = []
    for proposal in record.get("candidate_issues", []):
        item = select(proposal, "evidence_id hypothesis suggestion status")
        item["evidence"] = _evidence(proposal.get("evidence"))
        out["candidate_issues"].append(item)
    out["rounds"] = []
    for decision in record.get("rounds", []):
        item = select(decision, "round model_wait_ms")
        plan = decision.get("plan")
        if isinstance(plan, dict):
            item["plan"] = select(plan, "tool reason")
            item["plan"]["params"] = select(plan.get("params") or {}, _PARAMS)
        out["rounds"].append(item)
    out["executions"] = []
    verdict = record.get("verification")
    for step in record.get("executions", []):
        check = step.get("verification")
        require(step.get("status") == "verified" and confirmed({**(check or {}), "continue": False}),
                "工具调用未通过统一验证")
        item = select(step, "tool elapsed_ms status")
        item["params"] = select(step.get("params") or {}, _PARAMS)
        item["verification"] = select(check, "passed checks reason continue")
        out["executions"].append(item)
    if out["executions"]:
        last = out["executions"][-1]
        require(confirmed(last["verification"]), "尚需继续执行")
        if verdict is None:
            verdict = last["verification"]
    if verdict is not None:
        require(confirmed(verdict), "统一验证未通过或缺少检查项")
        out["verification"] = select(verdict, "passed checks reason")
    out["explanation"] = select(record.get("explanation") or {},
                                "summary interpretation recommendation warning source")
    mode = request["mode"]
    raw = record.get("result")
    if isinstance(raw, dict):
        for field in ("task_id", "case_id", "dataset_id", "sheet_index"):
            expected = record["task_id"] if field == "task_id" else request.get(field)
            require(raw.get(field) is None or raw[field] == expected, "任务与工具结果来源不一致")
    if mode == "diagnose":
        if isinstance(raw, dict):
            require(raw.get("verified", True) is True and raw.get("status", "succeeded") == "succeeded"
                    and ("verification" not in raw or confirmed(raw["verification"])),
                    "诊断结果不可发布")
            if "issues" in raw:
                out["issues"] = _issues(raw["issues"], record.get("source"), filename)
                out["result"] = {"issues": out["issues"]}
    else:
        require(verdict is not None, "算法结果缺少统一验证结论")
        if out["executions"]:
            require(out["executions"][-1]["tool"] == "run_" + mode, "最终工具与任务模式不一致")
        result = algorithm_result(mode, raw, record)
        out.update(result=result, metrics=result["metrics"])
        if mode == "anomaly":
            out["has_ground_truth"] = result["has_ground_truth"]
    return _clean(out, out.get("has_ground_truth") is True)


def _text(value: Any) -> str:
    if value is None or value == "":
        return "未提供"
    if isinstance(value, (list, dict)):
        value = json.dumps(value, ensure_ascii=False, allow_nan=False)
    plain = html.escape(" ".join(str(value).split()), quote=False)
    return re.sub(r"([\\\[\]*_\x60~|])", r"\\\1", plain)


def _issue_line(item, upload):
    evidence = item.get("evidence")
    loc = evidence if isinstance(evidence, dict) else {}
    filename = loc.get("file", item.get("file"))
    segments = [item.get("issue_id"), item.get("issue_type") or item.get("issue") or item.get("type"),
                filename, loc.get("column") or item.get("field"),
                loc.get("rule", item.get("rule")), item.get("description")]
    if item.get("count") is not None:
        segments.append(f"计数 {item['count']}")
    ids = loc.get("row_ids", item.get("row_ids", loc.get("row_id", item.get("row_id"))))
    lines = loc.get("source_lines", item.get("source_lines"))
    if ids is not None:
        segments.append("row_id " + str(ids))
    if lines is not None:
        logical = upload and isinstance(filename, str) and filename.lower().endswith((".json", ".jsonl", ".ndjson"))
        segments.append(("导出表逻辑行号 " if logical else "源行号 ") + str(lines))
    if evidence is not None and not isinstance(evidence, dict) and evidence != lines:
        segments.append("证据 " + str(evidence))
    segments.append(item.get("recommended_action") or item.get("suggestion"))
    return "- " + " · ".join(_text(v) for v in segments if v is not None)


def _detection_line(item, priority):
    return (f"- row_id {_text(item['row_id'])}　{priority}　{_text(item.get('column'))}　"
            f"{_text(item.get('anomaly_type'))}　分数 {_text(item.get('score'))}　"
            f"实际值 {_text(item.get('actual_value'))}　预期值 {_text(item.get('expected_value'))}")


def _anomaly_details(result):
    s = result["summary"]
    sections = ["## 异常检测"]
    if "anomaly_count" in s:
        sections.extend([
            f"共 {s['total_rows']} 行，预测异常 {s['anomaly_count']} 行（{s['anomaly_rate']:.2%}），"
            f"普通复核 {s['statistical_review_count']} 行，仅缺失 {s['missing_only_count']} 行，"
            f"未标记 {s['unflagged_count']} 行。",
            f"含缺失 {s['missing_rows']} 行，共 {s['missing_cells']} 个缺失单元格。"
            f"其中 {s['missing_and_anomaly_count']} 行同时属于预测异常，"
            f"{s['missing_and_review_count']} 行同时属于普通复核，均已按行去重。",
            "异常分数用于排序，实际错误仍需核实。",
        ])
        missing = {}
        for cell in result["missing_values"]:
            missing.setdefault(str(cell["row_id"]), []).append(cell["column"])
        for key, label in (("anomalies", "预测异常"), ("review_candidates", "普通复核")):
            if result[key]:
                sections.append("### " + label)
                for item in result[key]:
                    line = _detection_line(item, label)
                    fields = missing.get(str(item["row_id"]))
                    if fields:
                        line += "　同时缺失 " + "、".join(map(_text, fields))
                    sections.append(line)
        if result["missing_values"]:
            sections.append("### 缺失位置（按单元格）")
            sections.extend(f"- row_id {_text(cell['row_id'])}　字段 {_text(cell['column'])}"
                            for cell in result["missing_values"])
        return sections
    if "review_count" in s:
        summary = (f"共 {s['total_rows']} 行，待核查 {s['review_count']} 行"
                   f"（优先核查 {s['alert_count']} 行，普通核查 {s['ordinary_count']} 行）")
    else:
        summary = f"共 {s['total_rows']} 行，标记 {s['alert_count']} 行。未提供核查分级。"
    sections += [summary, "异常分数用于排序，实际错误仍需核实。"]
    for item in result["issues"]:
        priority = {"high": "优先核查", "review": "普通核查"}.get(item.get("priority"), "未分级")
        sections.append(_detection_line(item, priority))
    return sections


def _details(data):
    sections = []
    profile = data.get("profile", {})
    if profile:
        sections.extend(["## 数据画像", "　".join(label + " " + _text(value) for label, value in (
            ("文件", profile.get("file")), ("行数", profile.get("row_count", profile.get("rows"))),
            ("字段", profile.get("column_count", len(profile["fields"]) if "fields" in profile else None)),
            ("缺失单元格", profile.get("missing_cells")), ("重复涉及行", (profile.get("duplicate_summary") or {}).get("duplicate_rows"))
        ) if value is not None)])
    sections += ["## 数据质量诊断", f"问题清单共 {len(data['issues'])} 项。示例行标识仅用于回查。"
                 if data["issues"] else "未提供问题明细，不能据此断定没有问题。"]
    sections.extend(_issue_line(item, data.get("source") == "upload") for item in data["issues"])
    if data["status"] == "needs_review":
        return sections + ["## 复核提示", "仅供诊断和人工复核，未发布处理结果或效果指标。"]
    if data["candidate_issues"]:
        sections.append("## 画像提出的候选问题（待确认）")
        for c in data["candidate_issues"]:
            sections.append("- " + " · ".join(_text(c.get(k)) for k in ("evidence_id", "hypothesis", "evidence", "suggestion")))
    if data["rounds"]:
        sections.append("## 模型规划")
        for r in data["rounds"]:
            p = r.get("plan", {})
            sections.append(f"- 第 {_text(r.get('round'))} 轮　{_text(p.get('tool'))}　{_text(p.get('reason'))}")
    if data["executions"]:
        sections.append("## 实际工具调用")
        for step in data["executions"]:
            sections.append(f"- {_text(step.get('tool'))}　参数 {_text(step['params'])}　耗时 "
                            f"{_text(step.get('elapsed_ms'))} ms　{_text(step['verification'].get('reason'))}")
    result = data.get("result", {})
    metrics = result.get("metrics") or {}
    if data["request"]["mode"] == "completion":
        controlled = result.get("mode") == "controlled_completion"
        sections += ["## 补全遮蔽评测" if controlled else "## 缺失补全",
                     f"方法 {_text(result.get('method'))}　参数 {_text(result.get('parameters'))}"]
        if result.get("feature_names"):
            sections.append("参与字段　" + _text(result["feature_names"]))
        if controlled:
            rate = data["request"]["params"].get("missing_rate")
            if rate in (0.1, 0.2, 0.3):
                sections.append(f"设定遮蔽率 {rate:.0%}")
            sections.append(f"预测位置 {_text(result.get('imputed_cell_count'))} 处。仅有对照真值的遮蔽位置参与评测。")
        else:
            sections.append(f"原缺失单元格 {_text(result.get('missing_cell_count'))}　补全单元格 {_text(result.get('imputed_cell_count'))}")
        if result.get("imputed_cells"):
            sections.append("### 缺失位置与预测值（前 20 处）")
            for cell in result["imputed_cells"][:20]:
                sections.append(f"- row_id {_text(cell['row_id'])}　{_text(cell['column_name'])}　"
                                f"缺失 → {_text(cell['predicted_value'])}")
        if metrics.get("n_evaluated"):
            sections.append(f"人工遮蔽评测 {metrics['n_evaluated']} 个位置　MAE {_text(metrics.get('mae'))}　RMSE {_text(metrics.get('rmse'))}")
        else:
            sections.append(_text(metrics.get("reason") or "没有可核对的遮蔽评测结果。"))
        sections += [_text(w) for w in result.get("warnings", [])]
    if data["request"]["mode"] == "anomaly":
        sections.extend(_anomaly_details(result))
        relation = result.get("relationships")
        if relation:
            sections.append(f"候选关系 {_text(relation.get('proposed'))} 项，采纳 {_text(relation.get('accepted'))} 项。")
            if relation.get("fallback"):
                sections.append("回退说明　" + _text(relation["fallback"]))
        if metrics:
            sections.append("效果指标　" + "　".join(
                f"{key} {_text(value) if value is not None else '不可用'}" for key, value in metrics.items()))
        else:
            sections.append("未提供可核实的真值指标。")
    verdict = data.get("verification")
    sections += ["## 统一验证", "通过 · " + _text(verdict.get("reason")) if verdict else "未提供独立验证明细。"]
    if verdict:
        sections.append(_text(verdict["checks"]))
    if data["explanation"]:
        sections.append("## 已验证结果")
        sections.extend(_text(data["explanation"][key]) for key in
                        ("summary", "interpretation", "recommendation", "warning") if data["explanation"].get(key))
    return sections


def render_report(record: dict) -> dict[str, str]:
    """Render a public task snapshot as consistent UTF-8 JSON and Markdown strings."""
    data = _snapshot(record)
    content = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    req = data["request"]
    source = data.get("source")
    title = "数据质量诊断报告" if req.get("dataset_id") else "数据治理报告"
    if source == "mock":
        title += "（联调）"
    parts = ["# " + title, f"任务 {_text(data['task_id'])} · {data['status']}", _text(data.get("message")),
             "## 任务信息", f"模式　{_MODE[req['mode']]}　来源　{_text(source)}　规划来源　{_text(data.get('planner_source'))}",
             "目标　" + _text(req.get("goal")),
             ("数据集 " + _text(req["dataset_id"]) if req.get("dataset_id") else "案例 " + _text(req.get("case_id")))]
    if req.get("sheet_index") is not None:
        parts.append(f"工作表序号 {req['sheet_index']}（从 0 开始）")
    if "mock" in (source, data.get("planner_source"), data.get("result", {}).get("source")):
        parts.append("当前含模拟数据，不能用于正式评测。")
    if "replay" in (source, data.get("planner_source")):
        parts.append("缓存回放，不计入真实运行统计。")
    parts.extend(_details(data))
    parts += ["## 任务明细", "~~~json\n" + content + "\n~~~\n"]
    return {"json": content, "md": "\n\n".join(parts)}
