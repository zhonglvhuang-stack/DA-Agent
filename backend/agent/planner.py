"""每个任务只使用提交时选定的一个模型，控制器负责校验其计划。"""

from time import perf_counter

from pydantic import ValidationError

from agent.llm_client import request_model
from agent.prompts import PLANNER
from agent.tool_router import Rejected, allowed_tools, check_plan
from agent.trace import note
from contracts import TOOLS, Plan


async def request_plan(provider, prompt, task, history):
    """输入：选定模型、提示、任务和历史。输出：计划或错误及同一模型的尝试记录。"""
    # record 对应一轮规划。attempts 记录每次请求，plan 只有在格式和工具校验都通过后才有值。
    record = {"model": provider.model, "attempts": [], "plan": None}
    for index in range(2):
        # attempt 对应一次模型请求。index 为 1 时附加格式纠正提示，仍使用同一个模型。
        attempt = await request_model(
            provider, prompt, retry=index == 1, instruction=PLANNER
        )
        record["attempts"].append(attempt)
        if "error" in attempt:
            record["error"] = attempt["error"]
            break
        try:
            # content 是模型返回的 JSON 文本。解析成功后才能用 plan.tool 读取工具名。
            plan = Plan.model_validate_json(attempt["content"])
        except ValidationError as exc:
            note(
                "计划格式错误",
                "首次解析失败，追加格式提示并重试。"
                if index == 0
                else "已重试一次，停止规划。",
                errors=exc.errors(
                    include_input=False, include_url=False, include_context=False
                ),
            )
            attempt["error"] = "invalid_plan_format"
            if index == 1:
                record["error"] = "invalid_plan_format"
            continue
        try:
            check_plan(plan, task, history)
        except Rejected as exc:
            record["error"] = str(exc)
            break
        record.update(plan=plan.model_dump())
        break
    return record


def profile_context(profile, issues):
    """输入：画像与问题。输出：分析和规划共用的可外发摘要。"""
    # 仅发送汇总与诊断证据。遮蔽真值、注入标签、参考答案和工具原始输出均不传给模型。
    # 新接入的模块可能多返回调试字段，仅放行约定的画像和问题字段。
    public_profile = {
        key: profile[key]
        for key in (
            "file",
            "rows",
            "fields",
            "missing",
            "duplicates",
            "iqr_outliers",
            "iqr_skipped",
            "format_checks",
        )
        if key in profile
    }
    # evidence 只保留模型判断所需的问题、文件、字段、证据和说明。
    evidence = [
        {
            k: item[k]
            for k in (
                "issue",
                "file",
                "field",
                "evidence",
                "description",
                "count",
                "rule",
            )
            if k in item
        }
        for item in issues
    ]
    return public_profile, evidence


async def make_plan(
    task, profile, issues, history, provider, replay=None, *, candidates
):
    """输入：任务、画像、证据、候选问题、历史和模型来源。输出：本轮计划、尝试和耗时。"""
    start = perf_counter()
    allowed = allowed_tools(task, history)
    public_profile, evidence = profile_context(profile, issues)
    prompt = {
        "task": task.model_dump(exclude={"model_id", "dataset_id"}, exclude_none=True),
        "profile": public_profile,
        "issues": evidence,
        "candidate_issues": candidates,
        "allowed": allowed,
        "target": TOOLS[
            task.mode
        ],  # 最终要完成的工具，例如 completion 对应 run_completion。
        "verified_tools": [
            step["tool"] for step in history
        ],  # 此前通过验证的工具名，帮助模型决定下一步。
    }
    note(
        "构造规划上下文",
        "仅允许画像摘要、问题证据、任务和工具白名单进入提示。"
        if provider and replay is None
        else "本轮使用模拟或回放，没有发送模型请求。",
        prompt=prompt,
    )
    if replay is not None or provider is None:
        if replay is not None:
            source = "replay"
            plan = Plan.model_validate(replay)
        else:
            source = "mock"
            plan = Plan(
                tool=TOOLS[task.mode],
                params=task.params,
                reason="离线联调：按测试模式选择工具",
            )
        check_plan(plan, task, history)
        record = {"model": source, "plan": plan.model_dump(), "attempts": []}
    else:
        record = await request_plan(provider, prompt, task, history)
    return {
        "round": len(history) + 1,
        "model_id": task.model_id,
        **record,
        "model_wait_ms": round((perf_counter() - start) * 1000, 2),
    }
