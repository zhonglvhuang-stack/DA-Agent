"""工具执行后的统一检查。验证器只返回结论，不写回数据。"""

import math

import numpy as np

from .anomaly.detectors import MIN_ROWS, checked_params
from .anomaly.features import validate_row_ids
from .anomaly.validation import scene_checks
from .rule_checks import run_rule_checks


def _finite(value):
    """输入待检查值，输出是否为有限整数或浮点数。"""
    return type(value) in (int, float) and math.isfinite(value)


def _anomaly(context, result):
    """输入原始行号、检测配置和逐行结果，输出行映射、阈值、分数和计数检查。"""
    expected = context["row_ids"]
    validate_row_ids(expected)
    params = checked_params(context["params"])
    rows = result["rows"]
    if not isinstance(rows, list):
        raise TypeError("rows 必须是列表")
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
        "parameters": (
            result["method"] == params["method"]
            and checked_params(result["parameters"]) == params
            and result["parameters"] == params
        ),
        "length": len(rows) == len(expected) >= MIN_ROWS,
        "row_mapping": ids == list(expected)
        and all(type(x) in (int, str) for x in ids),
        "finite_scores": valid_scores,
        "binary_labels": valid_labels,
        "threshold": valid_cutoff,
        "score_label_match": valid_scores
        and valid_cutoff
        and all(row["label"] == int(row["score"] > cutoff) for row in rows),
        "counts": type(result["flagged_count"]) is int
        and result["flagged_count"] == count
        and _finite(result["flagged_ratio"])
        and math.isclose(result["flagged_ratio"], count / len(expected)),
        "runtime": _finite(result["runtime_seconds"])
        and result["runtime_seconds"] >= 0,
        "no_unverified_metrics": result["metrics"] is None,
    }


def _completion(context, result):
    # 只对照输入和可见位置。人工遮蔽真值不属于这个接口。
    """输入执行前可见值、掩码及预测，输出维度、有限性和可见值一致性检查。"""
    before = np.asarray(context["input"], dtype=float)
    mask = np.asarray(context["visible_mask"])
    after = np.asarray(result["prediction"])
    shape = before.ndim >= 2 and before.size > 0 and before.shape == after.shape
    mask_ok = mask.shape == before.shape and mask.dtype.kind == "b" and bool(mask.any())
    numeric = after.dtype.kind in "iuf"
    return {
        "shape": shape,
        "mask": mask_ok,
        "finite_prediction": numeric and bool(np.isfinite(after).all()),
        "visible_unchanged": (
            shape and mask_ok and numeric and np.array_equal(before[mask], after[mask])
        ),
    }


def _diagnose(context, result):
    """输入原表字段、行号和问题列表，输出证据能否定位到原表的检查结果。"""
    validate_row_ids(context["row_ids"])
    ids = set(context["row_ids"])
    fields = set(context["columns"])
    issues = result["issues"]
    if not isinstance(issues, list):
        raise TypeError("issues 必须是列表")
    for issue in issues:
        evidence = issue["evidence"]
        refs = evidence.get("row_ids", [])
        if refs:
            validate_row_ids(refs)
        if not (
            issue["type"]
            and evidence["file"]
            and evidence["file"] == context["file"]
            and evidence["column"] in fields
            and (set(refs) <= ids if refs else _finite(evidence.get("statistic")))
        ):
            return {"evidence": False}
    return {"evidence": True}


_CHECKS = {
    "anomaly": _anomaly,
    "completion": _completion,
    "diagnose": _diagnose,
    "scene": scene_checks,
}


def _verify_mode(context, result, special_checks=None) -> dict:
    """输入算法上下文、执行结果和专项检查，输出通过状态、逐项检查及失败原因。
    context 由执行前输入生成。工具未成功、格式损坏或必需检查缺失均拒绝。"""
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


def verify_completion(ctx, result):
    """输入执行前原表和 C 返回值，输出 D 校验结论，通过后仅对人工遮蔽真值计分。"""
    from .completion import calculate_metrics, completion_inputs

    matrix, visible, evaluation, fields, ids = completion_inputs(
        ctx["rows"], ctx["profile"], ctx["task"]["params"]
    )
    actual = np.asarray(result["imputed_mask"])
    artificial = "missing_rate" in ctx["task"]["params"]
    if result["mode"] != ("controlled_completion" if artificial else "real_completion"):
        raise ValueError("补全模式与任务不一致")
    if not artificial:
        cells = result["imputed_cells"]
        if len(cells) != int((~visible).sum()) or any(
            cell["row_id"] != ids[i]
            or cell["column_name"] != fields[j]
            or (cell["row_position"], cell["column_position"]) != (i, j)
            or cell["predicted_value"] != result["prediction"][i][j]
            for cell, (i, j) in zip(cells, np.argwhere(~visible), strict=True)
        ):
            raise ValueError("补全预测与单元格映射不一致")
    special = {
        "evaluation_mask_ok": (
            bool(evaluation.any()) == artificial
            and not np.any(evaluation & ~np.isfinite(matrix))
            and not np.any(evaluation & visible)
            and result["n_evaluated"] == int(evaluation.sum())
        ),
        "imputation_mask": actual.dtype.kind == "b"
        and np.array_equal(actual, ~visible)
        and int(actual.sum()) == result["imputed_cell_count"],
        "mapping": result["row_ids"] == ids and result["feature_names"] == fields,
        "validation": bool(result["validation"])
        and all(v is True for v in result["validation"].values()),
    }
    verdict = _verify_mode(
        {
            "mode": "completion",
            "input": np.where(visible, matrix, np.nan),
            "visible_mask": visible,
        },
        result,
        special,
    )
    if verdict["passed"] and artificial:
        metrics = calculate_metrics(matrix, result["prediction"], evaluation)
        if not all(math.isfinite(v) for v in metrics.values()):
            raise ValueError("补全评测结果非有限")
        verdict["metrics"] = metrics
    return verdict


def verify_anomaly(ctx, result):
    """输入原表和 D 的已验证报告，输出对行号、标记、分数和汇总的二次核对。"""
    if result["status"] != "succeeded" or result["verified"] is not True:
        return {
            "passed": False,
            "checks": {"execution": False},
            "reason": result.get("reason") or "D 未通过验证",
        }
    from agent.tabular import row_keys

    ids = row_keys(ctx["rows"], ctx["profile"])
    preds = result["predictions"]
    reviews = result["issues"]
    alerts = {p["row_id"] for p in preds if p["predicted_label"] == 1}
    summary = result["summary"]
    checks = {
        "execution": True,
        "row_ids": ids == result["row_ids"] == [p["row_id"] for p in preds],
        "binary_labels": all(
            type(p["predicted_label"]) is int and p["predicted_label"] in (0, 1)
            for p in preds
        )
        and result["labels"] == [p["predicted_label"] for p in preds],
        "finite_scores": all(
            math.isfinite(p["score"])
            and (p["score"] >= 1) == bool(p["predicted_label"])
            for p in preds
        )
        and result["scores"] == [p["score"] for p in preds],
        "totals": summary["total_rows"] == len(ids)
        and summary["alert_count"] == len(alerts)
        and summary["review_count"]
        == len(reviews)
        == len({r["row_id"] for r in reviews})
        and {r["row_id"] for r in reviews} <= set(ids)
        and alerts == {r["row_id"] for r in reviews if r["priority"] == "high"},
        "metric_scope": ("label_column" in ctx["task"]["params"])
        == (result["metrics"] is not None),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "reason": None if all(checks.values()) else "D 逐行检测结果校验失败",
    }


def verify_rules(ctx, result, checks):
    """输入 B 规则和原始行标识，输出 D 证据检查及预置和上传诊断的复算结果。"""
    profile = ctx["profile"]
    upload = profile.get("method") == "upload"
    ids = [r[0] if upload else r["row_id"] for r in ctx["rows"]]
    issues = []
    for item in result["issues"]:
        fields = item["field"] if isinstance(item["field"], list) else [item["field"]]
        refs = item["evidence"] if profile.get("source") == "B" else [item["evidence"]]
        if not fields or not refs:
            raise ValueError("缺少字段或源行号")
        for col in fields:
            issues.append(
                {
                    "type": item["issue"],
                    "evidence": {"column": col, "file": item["file"], "row_ids": refs},
                }
            )
    verdict = _verify_mode(
        {
            "mode": "diagnose",
            "row_ids": ids,
            "columns": profile["fields"],
            "file": profile["file"],
        },
        {"status": "succeeded", "issues": issues},
    )
    if profile.get("source") == "B" and verdict["passed"]:
        # 画像与规则应有相同分组数量。对同一列的不同格式规则分别核对。
        expected = {("duplicate", None, None): profile["duplicates"]}
        expected.update(
            {("missing", k, None): v for k, v in profile["missing"].items()}
        )
        expected.update(
            {("iqr_outlier", k, None): v for k, v in profile["iqr_outliers"].items()}
        )
        expected.update(
            {
                ("type_or_format_error", f["field"], f["rule"]): f["count"]
                for f in profile["format_checks"]
            }
        )
        actual = {
            (
                i["issue"],
                None if i["issue"] == "duplicate" else i["field"],
                i.get("rule"),
            ): i["count"]
            for i in result["issues"]
        }
        checks = {
            "record_count": len(ids) == profile["rows"],
            "totals": len(actual) == len(result["issues"])
            and actual == {k: v for k, v in expected.items() if v},
            "d_evidence": verdict["checks"]["evidence"],
            "evidence": result["issues"] == run_rule_checks(ctx["rows"], profile),
        }
        return {
            "passed": all(checks.values()),
            "checks": checks,
            "reason": None if all(checks.values()) else "B 规则数量或证据复算不一致",
            "iqr_fields": list(profile["iqr_outliers"]),
            "iqr_skipped": profile["iqr_skipped"],
        }
    return verdict


def verify_result(context, result, checks=None, *, special_checks=None):
    """输入任务上下文或 D 内部算法上下文，输出统一验证结论及可选评测指标。"""
    try:
        if "tool" not in context:
            if special_checks is not None and checks is not None:
                raise ValueError("专项检查重复传入")
            return _verify_mode(
                context, result, checks if special_checks is None else special_checks
            )
        match context["tool"]:
            case "run_completion":
                return verify_completion(context, result)
            case "run_anomaly":
                return verify_anomaly(context, result)
            case "run_rule_checks":
                return verify_rules(context, result, checks)
            case _:
                raise ValueError("未知工具")
    except (KeyError, ValueError, TypeError, AttributeError, IndexError, OverflowError):
        return {
            "passed": False,
            "checks": {"required_input": False},
            "reason": "验证输入缺失或结构不合法",
        }
