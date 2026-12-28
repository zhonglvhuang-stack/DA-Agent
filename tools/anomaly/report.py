"""将已验证的检测结果整理为 A 岗可直接序列化的报告，不修改原表或重新评分。"""

import json
import math

import numpy as np
import pandas as pd

from .semantic import run_semantic


def _value(value):
    """保留字符串行号和整数精度，缺失及非有限数统一为 JSON null。"""
    if isinstance(value, np.floating):
        value = float(value)
    elif isinstance(value, np.generic):
        value = value.item()
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (str, int)):
        return value
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _detail(source, method, kind, column=None, actual=None, expected=None, formula=None):
    actual, expected = _value(actual), _value(expected)
    gap = actual - expected if isinstance(actual, (int, float)) and expected is not None else None
    return {"source": source, "method": method, "anomaly_type": kind, "column": column,
            "actual_value": actual, "expected_value": expected, "difference": _value(gap),
            "formula": formula}


def _expression(op, fields, factor=1, intercept=0):
    """仅用于展示。运算符来自检测器的白名单，字段名始终作为文本。"""
    if op in ("sum", "product"):
        expr = (" + " if op == "sum" else " * ").join(fields)
    elif op == "ratio_sum":
        expr = f"{fields[0]} / ({fields[1]} + {fields[2]})"
    elif op in ("scale", "residual"):
        expr = fields[0]
    elif op == "upper_bound":
        return f"<= {fields[0]}"
    else:
        return None
    if factor != 1:
        expr = f"({expr}) * {factor}"
    return f"{expr} + ({intercept})" if intercept else expr


def _semantic_hits(frame, i, checks, evidence):
    for check in checks:
        name = check["id"]
        if not check["accepted"] or not evidence.at[i, f"flag_{name}"]:
            continue
        op, target = check["type"], check["target"]
        kind = {"regression": "regression_residual", "upper_bound": "upper_bound"}.get(
            op, "formula_violation")
        yield _detail("semantic", name, kind, target, frame.at[i, target],
                      evidence.at[i, f"expected_{name}"], _expression(op, check["features"]))


def _base_hits(frame, i, methods, rows):
    for name, spec in methods.items():
        if not rows.at[i, f"flag_{name}"]:
            continue
        kind, cfg = spec["kind"], spec["params"]
        if kind == "missing":
            # 直接取列名，避免按分隔符拆分时破坏含竖线的列名。
            for field in cfg["columns"]:
                if _value(frame.at[i, field]) is None:
                    yield _detail("base", name, kind, field)
        elif kind == "constraint" and cfg["op"] == "positive":
            for field in cfg["columns"]:
                if frame.at[i, field] <= 0:
                    yield _detail("base", name, "non_positive", field, frame.at[i, field])
        elif kind in ("constraint", "relation", "residual"):
            target = cfg["target"]
            formula = _expression(cfg["op"], cfg["columns"], cfg.get("factor", 1),
                                  cfg.get("intercept", 0))
            issue = "regression_residual" if kind == "residual" else "formula_violation"
            yield _detail("base", name, issue, target, frame.at[i, target],
                          rows.at[i, f"expected_{name}"], formula)
        elif kind == "aggregate_sum":
            target = cfg["target"]
            yield _detail("base", name, kind, target, frame.at[i, target], rows.at[i, "expected_sum"])
        elif kind == "cadence":
            yield _detail("base", name, kind, cfg["column"], rows.at[i, "interval_minutes"],
                          rows.at[i, "expected_minutes"])
        else:
            field = None
            if kind in ("mad", "iqr", "group_mad", "group_iqr", "rolling_mad", "rare"):
                field = rows.at[i, f"{name}_field"]
            elif kind == "peer_zero":
                field = cfg["value"]
            yield _detail("base", name, kind, field, frame.at[i, field] if field else None)


def _adaptive_hit(frame, i, rows):
    signal = rows.at[i, "primary_signal"] if "primary_signal" in rows else None
    if signal == "conditional":
        field = rows.at[i, "conditional_field"]
        return _detail("adaptive", signal, "regression_residual", field,
                       frame.at[i, field], rows.at[i, "expected"])
    if signal == "tail":
        field = rows.at[i, "tail_field"]
        return _detail("adaptive", signal, "tail", field, frame.at[i, field])
    if signal in ("isolation", "density"):
        return _detail("adaptive", signal, signal)
    return _detail("adaptive", "fusion", "fusion")


def format_anomaly_result(frame, result):
    """整理同一张原表和 run_semantic 的返回值，按最终待复核行去重。"""
    status = result["status"]
    summary = {"total_rows": len(frame), "alert_count": None, "review_count": None}
    report = {"status": status, "verified": False, "reason": None, "summary": summary,
              "relationships": None, "issues": []}
    if status in ("needs_review", "failed"):
        report["reason"] = result["verification"]["reason"]
        return report
    if status != "succeeded" or "semantic" not in result:
        raise ValueError("请传入 run_semantic 返回的完整结果")
    semantic, adaptive = result["semantic"], result["adaptive"]
    if not (result["verification"]["passed"] and adaptive["verified"] and semantic["verified"]):
        raise ValueError("不能导出未通过验证的检测结果")
    frame = frame.reset_index(drop=True)
    base, ranked, final, evidence = result["rows"], adaptive["rows"], semantic["rows"], semantic["evidence"]
    if ("row_id" not in frame or not frame.row_id.is_unique
            or any(not frame.row_id.equals(t.row_id) for t in (base, ranked, final, evidence))):
        raise ValueError("原表与检测结果的行标识或顺序不一致")
    alerts, reviews = int(final.alert.sum()), int(final.review.sum())
    if (semantic["counts"] != {"alert": alerts, "review": reviews}
            or (final.alert & ~final.review).any() or not np.isfinite(final.score).all()
            or not final.alert.equals(final.score.ge(1.))):
        raise ValueError("复核数量、优先级或分数无效")

    log = semantic["log"]
    # 仅传递关系判定和定位信息，不传递整表、模型内部参数或任意自由文本。
    public = ("id", "accepted", "type", "target", "features", "eligible", "flagged", "reason")
    report["relationships"] = {
        "proposed": log["proposed"], "accepted": log["accepted"], "fallback": log["fallback"],
        "checks": [{k: check[k] for k in public if k in check} for check in log["checks"]],
    }
    methods = result["plan"]["methods"]
    # 仅决定同一行中各条证据的显示次序，复核优先级使用最终检测结果。
    ordered = dict(sorted(methods.items(), key=lambda pair: pair[1]["category"] != "rule"))
    for i in final.index[final.review]:
        hits = list(_semantic_hits(frame, i, log["checks"], evidence))
        if ranked.at[i, "alert"] and not base.at[i, "alert"]:
            hits.append(_adaptive_hit(frame, i, ranked))
        hits.extend(_base_hits(frame, i, ordered, base))
        if not hits:
            hits.append(_detail("adaptive", "fusion", "fusion"))
        report["issues"].append({
            "row_id": _value(frame.at[i, "row_id"]), "score": float(final.at[i, "score"]),
            "priority": "high" if final.at[i, "alert"] else "review",
            **hits[0], "additional_evidence": hits[1:],
        })
    summary.update(alert_count=alerts, review_count=reviews)
    report["verified"] = True
    return report


def detect_for_a(frame, analysis=None, *, reference=None, schema=None, numeric_columns=(),
                 as_json=False):
    """一次完成检测与整理。默认返回字典，as_json=True 时返回严格 JSON 文本。"""
    result = run_semantic(frame, analysis, reference=reference, schema=schema,
                          numeric_columns=numeric_columns)
    report = format_anomaly_result(frame, result)
    return json.dumps(report, ensure_ascii=False, allow_nan=False) if as_json else report
