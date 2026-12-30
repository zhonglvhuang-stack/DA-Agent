"""A 的控制循环。模型只能提议，工具适用性、停止和发布由控制器决定。"""

import asyncio
from time import perf_counter

from agent.analysis import analyze, explain
from agent.planner import make_plan
from agent.store import TaskStore
from agent.tool_router import Rejected, execute_plan
from agent.trace import invoke, note, recording
from contracts import TOOLS, Plan

MAX_ROUNDS = 3  # 一次任务最多规划 3 轮。单轮内的 JSON 格式重试不占下一轮。


def publish(store: TaskStore, state, team, status, message, rows=None):
    """输入：任务、报告模块、终态和原因。输出：无，生成报告并最后发布终态。"""
    # snapshot 是交给 E 生成报告的本次状态副本，待复核时会删去不宜发布的字段。
    snapshot = dict(state, status=status, stage="done", message=message)
    if status != "succeeded":
        # 待复核报告只有诊断信息。来源回复及拒绝日志在任务审计记录中保留。
        snapshot = {
            k: snapshot[k]
            for k in (
                "task_id",
                "request",
                "source",
                "planner_source",
                "issues",
                "status",
                "message",
            )
        }
    # 报告与 Excel 在同一个终态提交，复核时不发布数据文件。
    note(
        "生成业务报告",
        "仅发布已验证结果，待复核时只交付诊断信息。",
        fields=list(snapshot),
        status=status,
    )
    excel = None
    if status == "succeeded" and state["result"].get("source") in ("B", "C", "D"):
        from agent.excel import export_result

        excel = export_result(
            rows, state["profile"], state["result"], team.export_table
        )
        state["excel_url"] = snapshot["excel_url"] = (
            f"/api/tasks/{state['task_id']}/report?format=xlsx"
        )
    reports = team.render_report(snapshot)
    if excel is not None:
        reports["xlsx"] = excel
    store.save(state, status, "done", message, reports)


async def run_task(
    store: TaskStore, state, task, team, provider, replay_id="", messages=None
):
    """输入：任务存储、任务、协作模块、模型源和回放编号。输出：无，进度及终态保存至指定存储。"""
    if not store.trace_enabled:
        return await _run_task(store, state, task, team, provider, replay_id, messages)
    with recording(state):
        await _run_task(store, state, task, team, provider, replay_id, messages)


async def _run_task(store, state, task, team, provider, replay_id, messages):
    """输入：已绑定记录环境的任务与各模块。输出：无，逐阶段保存数据。"""
    try:
        note(
            "任务开始",
            "按入队时绑定的模型与模块执行。",
            request=state["request"],
            model=provider.model if provider else state["planner_source"],
            replay_id=replay_id,
        )
        # task 描述用户提交的目标和参数。state 是随任务进度不断更新的字典。
        # team 提供 B、C、D、E 的函数。provider 是本次任务选定的模型连接配置。
        if messages:
            messages.start("analysis")
        # 获取数据并生成数据画像
        await asyncio.to_thread(
            store.save,
            state,
            "running",
            "profile",
            "读取上传的数据集" if task.dataset_id else "读取已登记的案例",
        )
        # rows 是各行数据（含稳定的 row_id），meta 保存文件名和来源等信息。
        rows, meta = await asyncio.to_thread(
            invoke,
            "load_dataset",
            team.load_dataset,
            {"case_id": task.dataset_id or task.case_id},
        )
        # profile 是 B 算出的统计摘要。例如 profile["rows"] 是行数，rows 才是行数据。
        profile = await asyncio.to_thread(
            invoke,
            "profile_dataframe",
            team.profile_dataframe,
            {"rows": rows, "meta": meta},
        )
        state["profile"] = profile
        # B 可直接交付初始问题清单，随后用实际规则检查的证据更新。
        state["issues"] = profile.get("issues", [])
        note(
            "画像检查",
            "行数和字段列表均不能为空。",
            rows=profile.get("rows"),
            fields=profile.get("fields"),
        )
        if not profile.get("rows") or not profile.get("fields"):
            raise Rejected("画像证据不足，需人工复核")
        if messages:
            messages.profile(profile)
        replay = (
            None  # 正常运行时为 None，回放时保存旧任务的逐轮计划，工具仍会重新执行。
        )
        if replay_id:
            original = await asyncio.to_thread(store.read_record, replay_id)
            # 回放时模型来源发生变化，只比较治理任务本身。
            request = {k: v for k, v in original["request"].items() if k != "model_id"}
            note(
                "回放核对",
                "仅限请求相同且成功的历史任务，忽略模型编号。",
                original=request,
                status=original["status"],
            )
            if (
                request != task.model_dump(exclude={"model_id"}, exclude_none=True)
                or original["status"] != "succeeded"
            ):
                raise Rejected("回放只接受相同请求的已成功任务")
            replay = original["rounds"]
            state["replay_task"] = replay_id

        # 两次分析调用独立于规划轮数。回放只复用计划，分析、解释按当前数据离线生成。
        model = None if replay is not None else provider
        state["analysis"] = {"source": "model" if model else "local", "attempts": []}
        await asyncio.to_thread(
            store.save, state, "running", "analyzing", "根据画像提出候选问题"
        )
        state["candidate_issues"] = await analyze(
            task, profile, state["issues"], model, state["analysis"]
        )
        if task.mode == "anomaly" and team.integrated:
            profile["relationships"] = state["analysis"].get("relationships", [])
        if messages:
            messages.issues(state["candidate_issues"])
        # history 和 state["executions"] 指向同一个列表。往 history 追加记录，state 也会更新。
        history = state["executions"]
        for index in range(MAX_ROUNDS):
            note(
                "开始规划",
                "以当前问题和已验证历史作为决策依据。",
                round_no=index + 1,
                limit=MAX_ROUNDS,
                issues=state["issues"],
                history=history,
            )
            if messages:
                messages.start("plan", index + 1)
            await asyncio.to_thread(
                store.save, state, "running", "planning", f"第 {index + 1} 轮规划"
            )
            if replay is not None and index >= len(replay):
                raise Rejected("没有可继续回放的计划")
            # 生成工具计划
            # decision 记录本轮模型请求、等待时间和候选计划。即使计划校验失败，也会记入 rounds。
            decision = await make_plan(
                task,
                profile,
                state["issues"],
                history,
                provider,
                replay[index]["plan"] if replay is not None else None,
                candidates=state["candidate_issues"],
            )
            if not store.trace_enabled:
                for attempt in decision["attempts"]:
                    attempt.pop("content", None)
            state["rounds"].append(decision)
            note(
                "规划结论",
                decision.get("error") or decision["plan"]["reason"],
                plan=decision["plan"],
                model=decision["model"],
                model_wait_ms=decision["model_wait_ms"],
            )
            if not decision["plan"]:
                raise Rejected(f"所选模型未生成合规计划，原因为 {decision['error']}")
            # 检查工具计划
            # plan 只取出本轮的工具名、参数和理由。例：plan.tool 为 run_completion。
            plan = Plan.model_validate(decision["plan"])
            if plan.tool == "review":
                raise Rejected(plan.reason)
            if messages:
                messages.plan(plan, profile)
                messages.start("execution", index + 1)
                messages.data(tool=plan.tool, params=plan.params)
            await asyncio.to_thread(
                store.save, state, "running", "executing", f"准备调用 {plan.tool}"
            )
            start = (
                perf_counter()
            )  # 从这里计时，单独统计本地工具耗时，不含等待模型或验证的时间。
            try:
                # 执行工具
                # result 是工具实际算出的数据，例如补全矩阵。此时还要等 D 验证。
                result = await asyncio.to_thread(
                    execute_plan, plan, task, history, team, rows, profile
                )
            except Rejected as exc:
                decision["rejection"] = str(exc)
                raise
            except Exception as exc:
                history.append(
                    {
                        "tool": plan.tool,
                        "params": plan.params,
                        "status": "error",
                        "error": type(exc).__name__,
                        "elapsed_ms": round((perf_counter() - start) * 1000, 2),
                    }
                )
                raise
            # step 是一次工具调用的日志。先记 executed，收到验证结论后再改为 verified 或 rejected。
            step = {
                "tool": plan.tool,
                "params": plan.params,
                "status": "executed",
                "elapsed_ms": round((perf_counter() - start) * 1000, 2),
            }
            history.append(step)
            if messages:
                messages.executed(step, result, profile)
                messages.start("verification", index + 1)
            await asyncio.to_thread(
                store.save, state, "running", "verifying", "等待 D 验证"
            )
            # context 把原始行、画像和请求交给 D，供它对照检查 result 的形状和行号。
            context = {
                "tool": plan.tool,
                "rows": rows,
                "profile": profile,
                "task": task.model_dump(),
            }
            # 验证执行结果
            # verdict 是 D 给出的结论。passed 表示整体是否通过，checks 记录各项检查，reason 说明原因。
            verdict = await asyncio.to_thread(
                invoke,
                "verify_result",
                team.verify_result,
                {
                    "context": context,
                    "result": result,
                    "checks": result.get("checks", {}),
                },
            )
            # history 里已有这个 step 的引用，因此补写验证结论时无需再 append 一次。
            step["verification"] = verdict
            invalid = (
                verdict.get("passed") is not True
                or not verdict.get("checks")
                or not all(flag is True for flag in verdict["checks"].values())
            )
            note(
                "验证裁决",
                "要求 passed 为真、checks 非空且每项严格为真。",
                accepted=not invalid,
                verdict=verdict,
            )
            if invalid:
                if messages:
                    messages.verify(verdict, False, "转人工复核", result)
                step["status"] = "rejected"
                raise Rejected(verdict.get("reason") or "工具结果无法验证")
            step["status"] = "verified"
            if "metrics" in verdict:
                result["metrics"] = verdict["metrics"]
            if plan.tool == "run_rule_checks":
                state["issues"] = result["issues"]
            # 可选的规则预检之后重新规划。任何失败都不能进入下一轮。

            # 例如补全任务第一轮只做了规则检查，目标 run_completion 尚未执行，下一轮会带上新证据。
            needs_more = (
                plan.tool != TOOLS[task.mode] or verdict.get("continue") is True
            )
            why = (
                "目标工具尚未执行"
                if plan.tool != TOOLS[task.mode]
                else ("验证模块要求继续" if needs_more else "目标工具已通过验证")
            )
            action = (
                ("重新规划" if index + 1 < MAX_ROUNDS else "轮数已满，转人工复核")
                if needs_more
                else "发布结果"
            )
            note(
                "下一步 · " + action,
                why,
                target=TOOLS[task.mode],
                actual=plan.tool,
                continue_flag=verdict.get("continue"),
                limit=MAX_ROUNDS,
            )
            if messages:
                messages.verify(
                    verdict, True, action if needs_more else "进入治理结论", result
                )
            if needs_more:
                continue
            # 只有目标工具通过验证且无需继续，才允许解释结果。
            await asyncio.to_thread(
                store.save, state, "running", "explaining", "解读已验证的目标结果"
            )
            if messages:
                messages.start("conclusion")
            state["explanation"] = {"attempts": []}
            interpretation = await explain(
                task,
                result,
                verdict,
                state["source"],
                model,
                state["explanation"],
                messages=messages,
            )
            state["explanation"].update(interpretation)
            if messages:
                text = interpretation.get("interpretation", interpretation["summary"])
                if interpretation.get("recommendation"):
                    text += "\n建议：" + interpretation["recommendation"]
                if text.startswith(messages.sent):
                    messages.text(text[len(messages.sent) :])
                messages.end(final=text)
            await asyncio.to_thread(
                store.save,
                state,
                "running",
                "report",
                "根据已验证结果生成报告和数据文件",
            )
            # 生成报告
            await asyncio.to_thread(
                publish,
                store,
                dict(state, result=result, metrics=result.get("metrics")),
                team,
                "succeeded",
                "任务已通过验证",
                rows,
            )
            return
        raise Rejected("已达到 3 轮上限，停止执行")
    except Rejected as exc:
        note("转人工复核", str(exc), stage=state["stage"])
        try:
            await asyncio.to_thread(
                publish, store, state, team, "needs_review", str(exc)
            )
        except Exception as report_error:  # noqa: BLE001 - 报告失败也必须写终态。
            await asyncio.to_thread(
                store.save, state, "failed", "report", type(report_error).__name__
            )
    except Exception as exc:  # noqa: BLE001 - 后台任务的最终错误边界。
        # 外部异常原文可能含密钥和本机路径，不向前端原样转发。
        await asyncio.to_thread(
            store.save,
            state,
            "failed",
            state["stage"],
            f"任务运行失败：{type(exc).__name__}",
        )
