"""工具执行后的统一检查。验证器只返回结论，不写回数据。"""

import math

import numpy as np

from .anomaly.detectors import MIN_ROWS, checked_params
from .anomaly.features import validate_row_ids
from .anomaly.validation import scene_checks


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _anomaly(context, result):
    expected = context["row_ids"]
    validate_row_ids(expected)
    params = checked_params(context["params"])
    rows = result["rows"]
    if not isinstance(rows, list):
        raise ValueError("rows 必须是列表")
    ids = [row["row_id"] for row in rows]
    labels = [row["label"] for row in rows]
    cutoff = result["threshold"]
    valid_scores = all(_finite(row["score"]) for row in rows)
    valid_labels = all(type(x) is int and x in (0, 1) for x in labels)
    valid_cutoff = _finite(cutoff) and result["higher_is_more_anomalous"] is True
    if params["method"] == "zscore":
        valid_cutoff = valid_cutoff and cutoff == params["threshold"]
    elif rows and valid_scores and valid_cutoff:
        # 与 PyOD 的阈值规则一致。并列分数可能使实际标记数小于预设比例。
        expected_cutoff = np.percentile(
            [row["score"] for row in rows], 100 * (1 - params["contamination"])
        )
        valid_cutoff = math.isclose(cutoff, expected_cutoff, abs_tol=1e-12)
    count = labels.count(1)
    return {
        "parameters": (result["method"] == params["method"]
                       and checked_params(result["parameters"]) == params
                       and result["parameters"] == params),
        "length": len(rows) == len(expected) >= MIN_ROWS,
        "row_mapping": ids == list(expected) and all(type(x) in (int, str) for x in ids),
        "finite_scores": valid_scores,
        "binary_labels": valid_labels,
        "threshold": valid_cutoff,
        "score_label_match": valid_scores and valid_cutoff and all(
            row["label"] == int(row["score"] > cutoff) for row in rows
        ),
        "counts": type(result["flagged_count"]) is int and result["flagged_count"] == count
                  and _finite(result["flagged_ratio"])
                  and math.isclose(result["flagged_ratio"], count / len(expected)),
        "runtime": _finite(result["runtime_seconds"]) and result["runtime_seconds"] >= 0,
        "no_unverified_metrics": result["metrics"] is None,
    }


def _completion(context, result):
    # 只对照输入和可见位置。人工遮蔽真值不属于这个接口。
    before = np.asarray(context["input"], dtype=float)
    mask = np.asarray(context["visible_mask"])
    after = np.asarray(result["prediction"])
    shape = before.ndim >= 2 and before.size > 0 and before.shape == after.shape
    mask_ok = mask.shape == before.shape and mask.dtype.kind == "b" and bool(mask.any())
    numeric = after.dtype.kind in "iuf"
    return {
        "shape": shape, "mask": mask_ok,
        "finite_prediction": numeric and bool(np.isfinite(after).all()),
        "visible_unchanged": (shape and mask_ok and numeric
                              and np.array_equal(before[mask], after[mask])),
    }


def _diagnose(context, result):
    validate_row_ids(context["row_ids"])
    ids = set(context["row_ids"])
    fields = set(context["columns"])
    issues = result["issues"]
    if not isinstance(issues, list):
        raise ValueError("issues 必须是列表")
    for issue in issues:
        evidence = issue["evidence"]
        refs = evidence.get("row_ids", [])
        if refs:
            validate_row_ids(refs)
        if not (issue["type"] and evidence["file"] and evidence["file"] == context["file"]
                and evidence["column"] in fields
                and (set(refs) <= ids if refs else _finite(evidence.get("statistic")))):
            return {"evidence": False}
    return {"evidence": True}


_CHECKS = {"anomaly": _anomaly, "completion": _completion, "diagnose": _diagnose,
           "scene": scene_checks}


def verify_result(context, result, special_checks=None) -> dict:
    """context 由执行前输入生成。工具未成功、格式损坏或必需检查缺失均拒绝。"""
    checks = {}
    try:
        mode = context["mode"]
        if mode not in _CHECKS:
            raise ValueError("未知任务模式")
        checks["execution"] = result["status"] == "succeeded"
        if not checks["execution"]:
            return {"passed": False, "checks": checks, "reason": "工具未成功执行"}
        checks.update(_CHECKS[mode](context, result))
        if mode == "completion" or special_checks is not None:
            if not isinstance(special_checks, dict) or not special_checks:
                raise ValueError("缺少专项检查结果")
            if mode == "completion" and "evaluation_mask_ok" not in special_checks:
                raise ValueError("缺少补全评价掩码检查")
            for name, passed in special_checks.items():
                checks[f"special.{name}"] = passed is True
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as error:
        checks["required_input"] = False
        return {"passed": False, "checks": checks, "reason": f"无法验证：{error}"}

    failed = [name for name, ok in checks.items() if not ok]
    reason = "未通过检查：" + "、".join(failed) if failed else None
    return {"passed": not failed, "checks": checks, "reason": reason}
