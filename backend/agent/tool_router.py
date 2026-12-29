"""只有本地控制器能决定调用哪个已登记的函数。"""

import math
from copy import deepcopy

from agent.trace import invoke, note
from contracts import TOOLS, Plan, Task


class Rejected(ValueError):
    """非法计划或不适用的输入。"""


def allowed_tools(task, history):
    """输入：任务和已执行记录。输出：当前轮可选的工具与唯一允许的参数。"""
    target = TOOLS[task.mode]  # 当前模式要求最终执行的工具，例如补全任务的 run_completion。
    allowed = {target: task.params}  # 初始只允许目标工具及用户已经确认的参数。
    # 数值任务可在实验前加做一次规则检查，不能跨模式执行另一类实验。
    if not history:
        allowed["run_rule_checks"] = {}
    allowed["review"] = {}
    return allowed


def check_plan(plan: Plan, task: Task, history):
    """输入：计划、已验证请求和执行历史。输出：合法计划；非法调用抛出 Rejected。"""
    options = allowed_tools(task, history)
    note(
        "核对工具白名单",
        "候选工具必须在本轮白名单中，参数的值和类型必须一致。",
        candidate=plan.model_dump(),
        allowed=options,
    )
    if plan.tool not in options:
        raise Rejected("未知工具或当前模式/阶段不允许调用")
    expected = options[plan.tool]  # 从白名单取出标准参数，与模型给出的 plan.params 逐项对照。
    # Python 中 True == 1。除数值外必须逐项检查类型，禁止模型改写 seed。
    if plan.params != expected or any(type(v) is not type(expected[k]) for k, v in plan.params.items()):
        raise Rejected("工具参数与已校验的请求不一致")
    note("工具校验通过", "工具名、参数值及类型均匹配。", tool=plan.tool)
    return plan


def check_mask(masked, mask, rate):
    """输入：遮蔽矩阵、可见掩码与比例。输出：通过时无返回值，违规时拒绝调用。"""
    if not masked or not masked[0] or len(masked) != len(mask):
        raise Rejected("空矩阵或掩码行数错误")
    hidden = 0  # 统计实际隐藏的单元格数，最后与请求的遮蔽比例核对。
    width = len(masked[0])
    for values, flags in zip(masked, mask):
        if len(values) != width or len(flags) != width:
            raise Rejected("掩码形状错误")
        for x, visible in zip(values, flags):
            if type(visible) is not bool or visible != (x is not None):
                raise Rejected("掩码与可见数据冲突")
            if visible and (type(x) not in (int, float) or not math.isfinite(x)):
                raise Rejected("可见值不是有限数")
            hidden += not visible
    note(
        "核对遮蔽数量",
        "掩码必须与矩阵等形，可见值必须为有限数，隐藏数必须为正且等于预期。",
        actual=hidden,
        expected=round(len(masked) * width * rate),
    )
    if not hidden or hidden != round(len(masked) * width * rate):
        raise Rejected("遮蔽数量不符合请求")


def execute_plan(plan, task, history, team, rows, profile):
    """输入：候选计划、任务、历史、模块和数据。输出：实际工具返回的字典。"""
    check_plan(plan, task, history)
    # 传给工具的是数据和参数的深拷贝，防止工具修改原始行或已记录的计划。
    data, params = deepcopy(rows), deepcopy(plan.params)
    # 显式白名单，不用 eval、动态导入或模型指定的文件路径。
    match plan.tool:
        case "run_rule_checks":
            return {
                "issues": invoke(
                    "run_rule_checks", team.run_rule_checks, {"rows": data, "profile": deepcopy(profile)}
                )
            }
        case "run_completion":
            # masked 中被隐藏的值为 None。mask 是同形状的布尔表，True 表示该位置仍可见。
            masked, mask = invoke(
                "prepare_completion", team.prepare_completion, {"rows": data, "params": params.copy()}
            )
            check_mask(masked, mask, params["missing_rate"])
            return invoke(
                "run_completion", team.run_completion, {"masked": masked, "mask": mask, "params": params}
            )
        case "run_anomaly":
            # features[i] 是第 i 行数值特征，ids[i] 保存对应的原始行号，供结果定位。
            features, ids = invoke("prepare_anomaly", team.prepare_anomaly, {"rows": data})
            note(
                "核对异常检测输入",
                "每行对应唯一标识，特征必须非空、等宽且数值有限。",
                ids=ids,
                rows=len(features),
            )
            if not features or len(features) != len(ids) or len(set(ids)) != len(ids):
                raise Rejected("异常检测输入与行标识不匹配")
            if not features[0] or any(
                len(row) != len(features[0])
                or any(type(x) not in (int, float) or not math.isfinite(x) for x in row)
                for row in features
            ):
                raise Rejected("异常特征含空值、非有限值或列数不一致")
            return invoke(
                "run_anomaly", team.run_anomaly, {"features": features, "ids": ids, "params": params}
            )
        case _:
            raise Rejected("未登记的工具")
