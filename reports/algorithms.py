"""Normalize the public C and D tool contracts without computing new scores."""
from collections.abc import Mapping
from math import isfinite


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def count(value):
    return type(value) is int and value >= 0


def require(condition, message):
    if not condition:
        raise ValueError(message)


def select(data, keys):
    return {key: data[key] for key in keys.split() if key in data}


def check_flags(flags):
    return isinstance(flags, dict) and bool(flags) and all(v is True for v in flags.values())


def confirmed(verdict):
    return (isinstance(verdict, dict) and verdict.get("passed") is True
            and check_flags(verdict.get("checks")) and not verdict.get("continue"))


def _verified(result):
    require(result.get("status", "succeeded") in ("succeeded", "completed", "verified")
            and result.get("verified", True) is True, "工具结果未通过验证")
    if "verification" in result:
        require(confirmed(result["verification"]), "工具验证结论无效")
    for field in ("checks", "validation"):
        if field in result:
            require(check_flags(result[field]), "专项检查未全部通过")


def _identifier(value):
    return (type(value) is int or isinstance(value, str) and bool(value.strip()))


def _completion(data, metrics):
    result = select(data, "mode method input_shape feature_names observed_cell_count missing_cell_count "
                          "imputed_cell_count missing_rate normalization validation warnings status checks source")
    if isinstance(data.get("parameters"), dict):
        result["parameters"] = select(data["parameters"], "rank random_state n_iter_max seed missing_rate")
    cells = data.get("imputed_cells")
    if cells is not None:
        require(isinstance(cells, list) and data.get("imputed_cell_count", len(cells)) == len(cells),
                "补全明细数量不一致")
        seen = set()
        result["imputed_cells"] = []
        for cell in cells:
            require(isinstance(cell, dict) and _identifier(cell.get("row_id"))
                    and _identifier(cell.get("column_name")) and finite(cell.get("predicted_value")),
                    "补全坐标或预测值无效")
            key = str(cell["row_id"]), str(cell["column_name"])
            require(key not in seen, "补全坐标重复")
            seen.add(key)
            result["imputed_cells"].append(select(
                cell, "row_id column_name predicted_value row_position column_position"))
    if data.get("mode") == "real_completion":
        result["metrics"] = {"mae": None, "rmse": None, "reason": "原生缺失无对照真值，不计算补全误差。"}
    elif metrics and count(metrics.get("n_evaluated")) and metrics["n_evaluated"] > 0:
        values = select(metrics, "n_evaluated mae rmse")
        require(all(v is None or finite(v) and v >= 0 for v in values.values()), "补全误差无效")
        result["metrics"] = values
    else:
        result["metrics"] = None
    # A's original protocol exposes only the prediction, not the held-out truth.
    if "prediction" in data:
        result["prediction"] = data["prediction"]
    return result


def _anomaly(data, metrics, truth):
    result = select(data, "source status verified method threshold checks higher_is_more_anomalous")
    summary = data.get("summary") or {}
    require(isinstance(summary, dict), "异常检测摘要无效")
    rows = data.get("predictions", data.get("rows"))
    if rows is None:
        ids, scores, labels = (data.get(k) for k in ("row_ids", "scores", "labels"))
        require(all(isinstance(x, list) for x in (ids, scores, labels))
                and len(ids) == len(scores) == len(labels), "检测结果与行标识未对齐")
        result.update(row_ids=ids, scores=scores, labels=labels)
        rows = [dict(row_id=i, score=s, predicted_label=l) for i, s, l in zip(ids, scores, labels)]
    if "predictions" in data:
        require(data.get("verified") is True and data.get("status") == "succeeded", "检测结果未经确认")
    require(isinstance(rows, list) and count(summary.get("total_rows", len(rows)))
            and summary.get("total_rows", len(rows)) == len(rows), "检测行数不一致")
    seen = set()
    predictions = []
    for row in rows:
        require(isinstance(row, dict) and _identifier(row.get("row_id"))
                and finite(row.get("score")), "检测明细无效")
        rid, label = row["row_id"], row.get("predicted_label", row.get("label"))
        require(str(rid) not in seen and type(label) is int and label in (0, 1), "行标识重复或标签无效")
        seen.add(str(rid))
        predictions.append(dict(row_id=rid, score=row["score"], predicted_label=label))
    if "row_ids" not in result:
        result["predictions"] = predictions
    alerts = sum(r["predicted_label"] for r in predictions)
    require(summary.get("alert_count", alerts) == alerts, "告警计数不一致")
    result["summary"] = {"total_rows": len(rows), "alert_count": alerts}
    issues = data.get("issues", [])
    if "review_count" in summary:
        n = summary["review_count"]
        require(count(n) and alerts <= n <= len(rows) and isinstance(issues, list)
                and n == len(issues), "待复核计数不一致")
        result["summary"]["review_count"] = n
    evidence_keys = "source method anomaly_type column actual_value expected_value difference formula"
    issue_ids = set()
    result["issues"] = []
    for item in issues:
        require(isinstance(item, dict) and _identifier(item.get("row_id")), "检测证据缺少行标识")
        key = str(item["row_id"])
        require(key in seen and key not in issue_ids, "检测证据行标识不一致")
        issue_ids.add(key)
        issue = select(item, "row_id priority score " + evidence_keys)
        issue["additional_evidence"] = [select(x, evidence_keys) for x in item.get("additional_evidence", [])]
        result["issues"].append(issue)
    if isinstance(data.get("relationships"), dict):
        result["relationships"] = select(data["relationships"], "proposed accepted fallback")
    # Only explicit truth may release detection performance. Predicted labels are not truth.
    result["metrics"] = None
    if truth and metrics:
        values = select(metrics, "accuracy precision recall f1 tp fp tn fn")
        for key, value in values.items():
            if key in ("tp", "fp", "tn", "fn"):
                require(count(value), "混淆矩阵计数无效")
            else:
                require(value is None or finite(value) and 0 <= value <= 1, "检测指标越界")
        confusion = [values.get(k) for k in ("tp", "fp", "tn", "fn")]
        if all(count(n) for n in confusion):
            require(sum(confusion) == len(rows), "真值样本量与检测结果不一致")
        result["metrics"] = values or None
    return result


def algorithm_result(mode, raw, record):
    # C's CompletionResult carries numpy matrices separately from the public report.
    if not isinstance(raw, Mapping):
        raw = getattr(raw, "report", None)
    require(isinstance(raw, Mapping), "缺少工具返回值")
    _verified(raw)
    data = raw.get("report", raw)
    require(isinstance(data, Mapping), "工具报告格式无效")
    _verified(data)
    metrics = data.get("metrics") or raw.get("metrics") or record.get("metrics")
    require(metrics is None or isinstance(metrics, dict), "指标格式无效")
    if mode == "completion":
        return _completion(data, metrics)
    flags = [layer[k] for layer in (record, raw, data, metrics or {})
             for k in ("has_ground_truth", "ground_truth_available", "has_true_labels") if k in layer]
    truth = bool(flags) and all(v is True for v in flags)
    return {**_anomaly(data, metrics, truth), "has_ground_truth": truth}
