"""规划前提出待核实问题，验证结束后解释结果。事实字段由后端填写。"""

from collections import Counter
from typing import Literal

from pydantic import Field, ValidationError

from agent.llm_client import request_model
from agent.planner import profile_context
from agent.prompts import ANALYZE, EXPLAIN
from agent.tool_router import Rejected
from agent.trace import note
from agent.upload_tools import totals
from contracts import Strict


class Hypothesis(Strict):
    evidence_id: str = Field(pattern=r"^E[1-9][0-9]*$")
    hypothesis: str = Field(min_length=1, max_length=500)
    suggestion: str = Field(min_length=1, max_length=500)


class Relationship(Strict):
    type: Literal["sum", "product", "upper_bound", "regression"]
    target: str = Field(min_length=1, max_length=128)
    features: list[str] = Field(min_length=1, max_length=10)


class Analysis(Strict):
    candidate_issues: list[Hypothesis] = Field(max_length=20)
    relationships: list[Relationship] = Field(default_factory=list, max_length=32)


class Explanation(Strict):
    interpretation: str = Field(min_length=1, max_length=1000)
    recommendation: str = Field(min_length=1, max_length=500)


async def structured_reply(provider, prompt, instruction, schema, log, on_text=None):
    """输入：模型、摘要、指令、响应类型及调用日志。输出：校验后的对象，失败返回空值。"""
    for retry in (False, True):
        attempt = await request_model(
            provider,
            prompt,
            retry,
            instruction=instruction,
            on_text=on_text if not retry else None,
        )
        # 原始正文只进管理员实录，避免将不合规回复作为业务数据发布。
        log.append({k: v for k, v in attempt.items() if k != "content"})
        if "error" in attempt:
            return None
        try:
            return schema.model_validate_json(attempt["content"])
        except ValidationError:
            log[-1]["error"] = "invalid_format"
    return None


def evidence_catalog(profile, issues):
    """输入：允许外发的画像和 B 的规则问题。输出：供模型引用、由程序回填的证据字典。"""
    facts = []
    for field in profile["fields"]:
        count = profile.get("missing", {}).get(field, 0)
        if type(count) is int and count > 0:
            facts.append({"issue": "missing", "field": field, "count": count})
        outliers = profile.get("iqr_outliers", {}).get(field, 0)
        if type(outliers) is int and outliers > 0:
            facts.append({"issue": "iqr_outlier", "field": field, "count": outliers})
    for check in profile.get("format_checks", []):
        facts.append({"issue": "type_or_format_error", **check})
    duplicates = profile.get("duplicates", 0)
    if type(duplicates) is int and duplicates > 0:
        facts.append(
            {"issue": "duplicate", "field": profile["fields"], "count": duplicates}
        )
    for issue in issues:
        if issue.get("issue") and issue.get("evidence"):
            facts.append(issue)
    return {
        f"E{i}": {"file": profile.get("file"), **fact}
        for i, fact in enumerate(facts, 1)
    }


async def analyze(task, profile, issues, provider, record):
    """输入：任务、B 的画像和证据、模型及日志。输出：绑定真实证据的待确认问题。"""
    public, rules = profile_context(profile, issues)
    evidence = evidence_catalog(public, rules)
    note("画像证据", "编号对应原始统计或 B 的规则证据。", evidence=evidence)
    if provider:
        prompt = {
            "stage": "analyzing",
            "goal": task.goal,
            "mode": task.mode,
            "profile": public,
            "evidence": evidence,
        }
        reply = await structured_reply(
            provider, prompt, ANALYZE, Analysis, record["attempts"]
        )
        if reply is None:
            raise Rejected("候选问题分析失败：" + record["attempts"][-1]["error"])
        proposed = reply.candidate_issues
        if task.mode == "anomaly":
            record["relationships"] = [r.model_dump() for r in reply.relationships]
    else:
        # 离线模式按本次画像重建，回放旧计划时也不复用旧统计。
        proposed = [
            Hypothesis(
                evidence_id=key,
                hypothesis={
                    "missing": "字段缺失可能影响统计完整性。",
                    "iqr_outlier": "数值超出四分位距围栏，可能存在离群观测。",
                    "duplicate": "重复记录可能导致重复计数。",
                    "type_or_format_error": f"字段「{fact.get('field')}」{fact.get('description', '格式异常')}，请核实。",
                }.get(fact["issue"], "规则提示的问题可能影响数据使用。"),
                suggestion="核对原始记录和字段定义。",
            )
            for key, fact in list(evidence.items())[:20]
        ]
    candidates, seen = [], set()
    for item in proposed:
        key = item.evidence_id
        if key not in evidence or key in seen:
            raise Rejected("候选问题引用了不存在或重复的证据编号")
        seen.add(key)
        candidates.append(
            {**item.model_dump(), "evidence": evidence[key], "status": "pending"}
        )
    note("候选问题", "仅核对证据引用，问题假设仍待确认。", candidate_issues=candidates)
    return candidates


def verified_summary(task, result, verdict, source):
    """输入：通过验证的目标工具输出。输出：仅含合计数和验证范围的摘要，不包含预测或实验真值。"""
    facts = {"mode": task.mode, "source": source, "checks": list(verdict["checks"])}
    if task.mode == "diagnose" and result.get("source") == "B":
        counts = totals(result["issues"])
        facts.update(
            iqr_fields=verdict["iqr_fields"], iqr_skipped=verdict["iqr_skipped"]
        )
        facts["issue_counts"] = {
            k: counts.get(k, 0) for k in ("missing", "duplicate", "iqr_outlier")
        }
        facts["groups"] = [
            {
                k: i[k]
                for k in ("field", "issue", "count", "rule", "description")
                if k in i
            }
            for i in result["issues"]
        ]
        summary = f"缺失单元格 {counts.get('missing', 0)} 个，重复记录 {counts.get('duplicate', 0)} 条。"
        if counts.get("type_or_format_error"):
            facts["issue_counts"]["type_or_format_error"] = counts[
                "type_or_format_error"
            ]
            summary += f"类型或格式规则命中 {counts['type_or_format_error']} 次。"
        if facts["iqr_fields"]:
            summary += f"在 {len(facts['iqr_fields'])} 个适用数值列中发现可疑离群值 {counts.get('iqr_outlier', 0)} 个。"
        else:
            facts["issue_counts"]["iqr_outlier"] = None
            summary += "无适用数值列，跳过离群检查。"
        summary += "仅完成诊断，未改写原始文件。"
    elif task.mode == "diagnose":
        if len(result["issues"]) == 1 and "cells" in result["issues"][0]:
            issue = result["issues"][0]
            facts.update(
                fields=issue["field"],
                distribution=issue["cells"],
                pair_count=issue["pair_count"],
            )
        counts = Counter(i["issue"] for i in result["issues"])
        facts["issue_counts"] = dict(counts)
        summary = f"规则检查返回 {sum(counts.values())} 条问题记录，未修改原始数据。"
    elif result.get("source") == "C":
        facts.update(
            method=result["method"],
            completion_mode=result["mode"],
            rows=result["input_shape"][0],
            columns=result["input_shape"][1],
            imputed_cell_count=result["imputed_cell_count"],
            metrics=result["metrics"],
        )
        if result["mode"] == "real_completion":
            summary = f"已为 {result['imputed_cell_count']} 个真实缺失位置生成预测，已有值保持不变。没有真值，无法计算误差。原文件未改写。"
        else:
            metrics = result["metrics"]
            summary = (
                f"人工遮蔽 {metrics['n_evaluated']} 个已知值，平均绝对误差 {metrics['mae']:.3g}，"
                f"均方根误差 {metrics['rmse']:.3g}。真实缺失项不参与评分。"
            )
    elif result.get("source") == "D":
        s = result["summary"]
        facts.update(**s, metrics=result["metrics"])
        summary = f"共检测 {s['total_rows']} 行，建议复核 {s['review_count']} 行，其中 {s['alert_count']} 行优先核查。"
        if not result["metrics"]:
            summary += "未提供真实异常标签，无法计算准确率。"
        else:
            summary += (
                f"按指定的真实标签评测，准确率 {result['metrics']['accuracy']:.2%}。"
            )
    elif task.mode == "completion":
        matrix = result["prediction"]
        facts.update(
            rows=len(matrix),
            columns=len(matrix[0]),
            missing_rate=task.params["missing_rate"],
        )
        summary = f"人工遮蔽实验返回 {len(matrix)} 行、{len(matrix[0])} 列预测，形状通过不代表预测准确。"
    else:
        count = sum(label == 1 for label in result["labels"])
        facts.update(rows=len(result["labels"]), flagged=count)
        summary = f"共检测 {facts['rows']} 行，其中 {count} 行被标记为可疑，仍需复核。"
    if source == "mock" or result.get("source") == "mock":
        facts["source"] = "mock"
        summary += "本次使用模拟工具，仅供联调。"
    return facts, summary


async def explain(task, result, verdict, source, provider, record, messages=None):
    """输入：已验证结果、来源与模型。输出：客观摘要及解读，模型失败时保留本地摘要。"""
    facts, summary = verified_summary(task, result, verdict, source)
    output = {"facts": facts, "summary": summary, "source": "local"}
    if provider:
        prompt = {"stage": "explaining", "goal": task.goal, "verified_result": facts}
        reply = await structured_reply(
            provider,
            prompt,
            EXPLAIN,
            Explanation,
            record["attempts"],
            messages.text if messages and messages.live_text else None,
        )
        if reply:
            output.update(**reply.model_dump(), source="model")
        else:
            output["warning"] = "模型解读不可用，仅展示已验证结果的本地摘要。"
    note("结果解释", "事实由程序汇总，模型仅补充解读和建议。", explanation=output)
    return output
