"""以执行前输入复核检测记录，并独立校验覆盖、分数阈值及汇总关系。"""

import math

import numpy as np
import pandas as pd

from .fusion import fuse
from .scenes import evaluate_method


def _threshold_matches(name, spec, table, log):
    """输入方法名、配置、结果表和执行记录，输出阈值与标记是否一致。"""
    kind, cfg = spec["kind"], spec["params"]
    eligible, flag = table[f"eligible_{name}"], table[f"flag_{name}"]
    if kind in {"iforest", "lof", "mad", "iqr", "group_mad", "group_iqr", "rolling_mad"}:
        scores = table[f"{name}_score"]
        if kind in {"iforest", "lof"}:
            lo, hi = np.nanpercentile(scores, [25, 75])
            threshold = hi + cfg["fence"] * (hi - lo)
            if not math.isclose(threshold, log["threshold"], abs_tol=1e-12):
                return False
            available = scores.notna() & bool(hi > lo)
        else:
            threshold = cfg.get("multiplier", cfg.get("cutoff"))
            available = scores.notna()
        # PyOD 的 Isolation Forest 决策分数经过偏移，负值有效。
        return (available.equals(eligible) and (kind == "iforest" or scores[eligible].ge(0).all())
                and flag.equals(available & scores.gt(threshold)))
    if kind == "rare":
        return flag.equals(eligible & table.min_frequency.lt(cfg["rate"]) & table.rare_count_limit_met)
    if kind == "cadence":
        return flag.equals(eligible & table.interval_minutes.ne(table.expected_minutes))
    if kind == "constraint" and cfg["op"] != "positive":
        return flag.equals(eligible & table[f"gap_{name}"].gt(cfg["tolerance"]))
    if kind == "relation":
        limit = cfg["atol"] + cfg["rtol"] * table[f"expected_{name}"].abs()
        return flag.equals(eligible & table[f"gap_{name}"].gt(limit))
    if kind == "residual":
        return flag.equals(eligible & table[f"{name}_score"].gt(cfg["cutoff"]))
    return True


def scene_checks(context, result):
    """输入原始场景上下文和结果，输出逐项验证的布尔值字典。"""
    frame, plan = context["frame"], context["plan"]
    table, logs = result["rows"], result["logs"]
    reference = context.get("reference", context.get("weather"))
    methods = plan["methods"]
    flags = {k[5:] for k in table if k.startswith("flag_")}
    if (not methods or flags != set(methods) or set(logs) != set(methods)
            or not table.columns.is_unique or result.get("plan", plan) != plan):
        raise ValueError("实际检查与准入计划不一致")
    if not table.row_id.equals(frame.row_id) or not table.row_id.is_unique:
        raise ValueError("输出与原始行错位")
    checks = {"row_mapping": True, "no_ground_truth": result["metrics"] is None,
              "no_infinity": not np.isinf(table.select_dtypes("number").to_numpy()).any()}
    expected_columns = {"row_id"}
    for name, spec in methods.items():
        flag, eligible = table[f"flag_{name}"], table[f"eligible_{name}"]
        if flag.dtype != bool or eligible.dtype != bool:
            raise ValueError(f"{name} 的检查结果必须为布尔值")
        # 复跑时从原表取值，不使用待验证的中间列、分数或聚合日志。
        evidence, log = evaluate_method(frame, reference, plan, name)
        expected_columns.update(evidence.columns)
        checks[f"check.{name}"] = (
            not (flag & ~eligible).any() and logs[name] == log
            and table[evidence.columns].equals(evidence)
            and _threshold_matches(name, spec, table, log)
        )
    if "counts" in result:
        groups = {k: pd.Series(False, index=frame.index)
                  for k in ("rule", "statistical", "needs_review")}
        for method, spec in methods.items():
            groups[spec["category"]] |= table[f"flag_{method}"]
        groups["review"] = groups["rule"] | groups["statistical"] | groups["needs_review"]
        priority = fuse(table, methods)
        expected_columns.update(priority)
        groups["alert"] = priority.alert
        checks["fusion"] = (table[priority.columns].equals(priority)
                            and not (table.alert & ~groups["review"]).any())
        expected_columns.update(groups)
        checks["summary"] = (all(table[k].equals(v) for k, v in groups.items())
                             and result["counts"] == {k: int(v.sum()) for k, v in groups.items()})
    checks["columns"] = set(table.columns) == expected_columns
    return {name: bool(value) for name, value in checks.items()}
