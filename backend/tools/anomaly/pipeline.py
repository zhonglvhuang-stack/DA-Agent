"""D 岗内存接口。所有已发布记录都经过输入回查和输出验证。"""

from copy import deepcopy
from time import perf_counter

from .fusion import fuse
from .scenes import execute
from .selector import build_detection_plan


def aggregate_results(rows, plan):
    """输入逐行检测结果与计划，输出各方法的统计数量。
    按证据类别保留重叠标志，复核清单按原记录去重。"""
    counts = {}
    for category in ("rule", "statistical", "needs_review"):
        flags = [f"flag_{k}" for k, spec in plan["methods"].items()
                 if spec["category"] == category]
        rows[category] = rows[flags].any(axis=1)
        counts[category] = int(rows[category].sum())
    rows["review"] = rows[list(counts)].any(axis=1)
    counts["review"] = int(rows.review.sum())
    priorities = fuse(rows, plan["methods"])
    rows[priorities.columns] = priorities
    counts["alert"] = int(rows.alert.sum())
    return counts


def run_detection(frame, plan=None, *, reference=None, schema=None, numeric_columns=()):
    """输入数据表、检测计划和可选对照表，输出含验证结论的检测结果。
    可传入已预览的计划，执行前必须与当前输入重新推导出的计划一致。"""
    from ..verifier import verify_result

    start = perf_counter()
    frame = frame.reset_index(drop=True)
    if reference is not None:
        reference = reference.reset_index(drop=True)
    current = build_detection_plan(frame, reference, schema=schema, numeric_columns=numeric_columns)
    if plan is not None and plan != current:
        raise ValueError("检测计划与输入或配置不一致，请重新生成")
    plan = current
    if not plan["methods"]:
        return {"status": "needs_review", "plan": plan, "metrics": None,
                "verification": {"passed": False, "checks": {},
                                 "reason": "、".join(plan["skipped"].values())}}
    context = {"mode": "scene", "frame": frame, "reference": reference, "plan": deepcopy(plan)}
    rows, logs = execute(frame, plan, reference)
    counts = aggregate_results(rows, plan)
    result = {"status": "succeeded", "plan": plan, "rows": rows, "logs": logs,
              "metrics": None, "counts": counts}
    verdict = verify_result(context, result)
    if not verdict["passed"]:
        return {"status": "failed", "plan": plan, "verification": verdict, "metrics": None}
    result.update(verification=verdict, runtime_seconds=perf_counter() - start)
    return result


def run_auto(frame, weather=None, *, reference=None, schema=None, numeric_columns=()):
    """输入数据表和可选参考表，输出自动选定方案的检测结果。
    检测带唯一 row_id 的 DataFrame，按需接收一张对照表及业务约束。

    不读写文件，不修改原表。成功时 rows 是已通过验证的 DataFrame，
    其他状态从 verification.reason 读取原因。输入不合法时抛出 ValueError。
    """
    if weather is not None and reference is not None:
        raise ValueError("请只提供一张对照表")
    return run_detection(frame, reference=weather if reference is None else reference,
                         schema=schema, numeric_columns=numeric_columns)
