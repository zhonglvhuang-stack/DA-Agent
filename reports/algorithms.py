"""Normalize the public C and D tool contracts without computing new scores."""
from collections.abc import Mapping
from math import isclose, isfinite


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
    # A's integrated C output maps the predicted matrix back to source cells.
    # The imputation mask can include original gaps as well as held-out values.
    if "prediction" in data:
        result["prediction"] = data["prediction"]
        if data.get("source") == "C" and "imputed_mask" in data:
            ids, fields = data.get("row_ids"), data.get("feature_names")
            matrix, mask = data["prediction"], data["imputed_mask"]
            require(all(isinstance(v, list) and v for v in (ids, fields, matrix, mask))
                    and len(ids) == len(matrix) == len(mask)
                    and all(_identifier(v) for v in ids + fields)
                    and len(set(map(str, ids))) == len(ids)
                    and len(set(map(str, fields))) == len(fields), "补全矩阵行列标识无效")
            n = 0
            for values, flags in zip(matrix, mask):
                require(isinstance(values, list) and isinstance(flags, list)
                        and len(values) == len(flags) == len(fields)
                        and all(map(finite, values)) and all(type(flag) is bool for flag in flags),
                        "补全矩阵与掩码不一致")
                n += sum(flags)
            require(data.get("imputed_cell_count") == n
                    and (result["metrics"] or {}).get("n_evaluated", 0) <= n,
                    "预测位置或评测数量不一致")
            result.update(row_ids=ids, imputed_mask=mask)
    return result


_DETAIL_KEYS = "source method anomaly_type column actual_value expected_value difference formula"
_SPLIT_LISTS = ("anomalies", "review_candidates", "missing_values")


def _public_issue(item):
    issue = select(item, "row_id priority score " + _DETAIL_KEYS)
    extra = item.get("additional_evidence", [])
    require(isinstance(extra, list) and all(isinstance(x, dict) for x in extra), "补充证据格式无效")
    issue["additional_evidence"] = [select(x, _DETAIL_KEYS) for x in extra]
    return issue


def _split_findings(data, summary, by_id, flagged):
    """Check D's separate row lists and cell list against the complete predictions."""
    require(isinstance(data.get("predictions"), list) and by_id
            and all(isinstance(data.get(name), list) for name in _SPLIT_LISTS)
            and {"total_rows", "anomaly_count", "statistical_review_count"} <= summary.keys(),
            "异常检测分组明细不完整")
    result = {name: [] for name in _SPLIT_LISTS}
    groups = {}
    for name, priority in (("anomalies", "high"), ("review_candidates", "review")):
        ids = groups[name] = set()
        for item in data[name]:
            require(isinstance(item, dict) and _identifier(item.get("row_id")), "检测证据缺少行标识")
            key = str(item["row_id"])
            require(key in by_id and key not in ids, "检测证据行标识不一致")
            require((key in flagged) == (priority == "high") and item.get("priority", priority) == priority,
                    "核查级别与预测标签不一致")
            score = item.get("score", by_id[key]["score"])
            require(finite(score) and score == by_id[key]["score"], "检测证据与预测分数不一致")
            issue = _public_issue(item)
            issue.update(priority=priority, score=score)
            for part in (item, *item.get("additional_evidence", [])):
                require(part.get("anomaly_type") != "missing" and str(part.get("row_id", key)) == key,
                        "分组证据含缺失项或其他行的证据")
            ids.add(key)
            result[name].append(issue)
    require(groups["anomalies"] == flagged, "缺少预测异常证据")
    reviews = groups["review_candidates"]
    cells, missing = set(), set()
    for cell in data["missing_values"]:
        require(isinstance(cell, dict) and _identifier(cell.get("row_id"))
                and isinstance(cell.get("column"), str) and cell["column"].strip(), "缺失位置无效")
        key, column = str(cell["row_id"]), cell["column"]
        require(key in by_id and (key, column) not in cells, "缺失位置重复或行标识不一致")
        cells.add((key, column))
        missing.add(key)
        result["missing_values"].append(select(cell, "row_id column"))

    # One row can have several missing cells as well as a non-missing finding.
    expected = {
        "total_rows": len(by_id), "anomaly_count": len(flagged), "statistical_review_count": len(reviews),
        "missing_cells": len(cells), "missing_rows": len(missing), "missing_only_count": len(missing - flagged - reviews),
        "missing_and_anomaly_count": len(missing & flagged), "missing_and_review_count": len(missing & reviews),
        "unflagged_count": len(by_id) - len(missing | flagged | reviews),
    }
    for key, value in expected.items():
        if key in summary:
            require(count(summary[key]) and summary[key] == value, f"异常分组计数不一致：{key}")
    if "review_count" in summary:
        require(count(summary["review_count"]) and summary["review_count"] == len(by_id) - expected["unflagged_count"],
                "旧版待复核计数与分组结果不一致")
    result["summary"] = expected
    rate = summary.get("anomaly_rate", len(flagged) / len(by_id))
    require(finite(rate) and 0 <= rate <= 1 and isclose(rate, len(flagged) / len(by_id), abs_tol=1e-9),
            "预测异常占比不一致")
    result["summary"]["anomaly_rate"] = rate
    return result


def _check_detection_sources(data, rows, groups, profile, scope):
    for key in ("row_count", "total_rows", "n_rows", "rows"):
        if isinstance(profile.get(key), (int, float)):
            require(count(profile[key]) and profile[key] == len(rows), "画像与检测行数不一致")

    def entries():
        yield profile
        yield data
        yield from rows
        for name in groups:
            for item in data.get(name, []):
                yield item
                if name != "missing_values":
                    yield from item.get("additional_evidence", [])

    filenames = set()
    for entry in entries():
        for key in ("file", "source_file", "filename", "file_name"):
            value = entry.get(key)
            if isinstance(value, str) and value.strip():
                filenames.add(value.strip())
        if scope:
            for key in ("task_id", "case_id", "dataset_id", "sheet_index"):
                if entry.get(key) is not None:
                    require(entry[key] == scope.get(key), "检测证据与任务来源不一致")
    require(len(filenames) <= 1, "核查证据与检测文件不一致")


def _anomaly(data, metrics, truth, profile, scope=None):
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
    by_id = {}
    for row in rows:
        require(isinstance(row, dict) and _identifier(row.get("row_id"))
                and finite(row.get("score")), "检测明细无效")
        rid, label = row["row_id"], row.get("predicted_label", row.get("label"))
        require(str(rid) not in by_id and type(label) is int and label in (0, 1), "行标识重复或标签无效")
        by_id[str(rid)] = dict(row_id=rid, score=row["score"], predicted_label=label)
    if "row_ids" not in result:
        result["predictions"] = list(by_id.values())
    flagged = {key for key, row in by_id.items() if row["predicted_label"] == 1}
    alerts = len(flagged)
    require(count(summary.get("alert_count", alerts)) and summary.get("alert_count", alerts) == alerts, "告警计数不一致")
    # A generic legacy chart can also contain an "anomalies" property.
    split = ("review_candidates" in data or "missing_values" in data
             or "anomaly_count" in summary or "statistical_review_count" in summary)
    if split:
        result.update(_split_findings(data, summary, by_id, flagged))
    else:
        result.update(_legacy_findings(data, summary, by_id, flagged))
    if split or "review_count" in summary:
        groups = _SPLIT_LISTS if split else ("issues",)
        _check_detection_sources(data, rows, groups, profile, scope)
    if isinstance(data.get("relationships"), dict):
        result["relationships"] = select(data["relationships"], "proposed accepted fallback")
        result["relationships"]["checks"] = [
            select(item, "id accepted type target features eligible flagged reason")
            for item in data["relationships"].get("checks", []) if isinstance(item, dict)]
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


def _legacy_findings(data, summary, by_id, flagged):
    alerts = len(flagged)
    result = {"summary": {"total_rows": len(by_id), "alert_count": alerts}, "issues": []}
    issues = data.get("issues", [])
    require(isinstance(issues, list), "检测证据格式无效")
    if "review_count" in summary:
        n = summary["review_count"]
        require(count(n) and alerts <= n <= len(by_id) and n == len(issues), "待复核计数不一致")
        require(count(summary.get("ordinary_count", n - alerts))
                and summary.get("ordinary_count", n - alerts) == n - alerts, "普通核查计数不一致")
        result["summary"]["review_count"] = n
        result["summary"]["ordinary_count"] = n - alerts
    issue_ids = set()
    for item in issues:
        require(isinstance(item, dict) and _identifier(item.get("row_id")), "检测证据缺少行标识")
        key = str(item["row_id"])
        require(key in by_id and key not in issue_ids, "检测证据行标识不一致")
        issue_ids.add(key)
        if "review_count" in summary:
            expected = "high" if key in flagged else "review"
            require(item.get("priority") == expected, "核查级别与预测标签不一致")
        result["issues"].append(_public_issue(item))
    if "review_count" in summary:
        require(flagged <= issue_ids, "缺少优先核查证据")
    return result


def _verified_label(record, data):
    """A's integrated uploads confirm evaluation scope in the final D check."""
    request = record["request"]
    label = (request.get("params") or {}).get("label_column")
    executions = record.get("executions") or []
    last = executions[-1] if executions else {}
    verdict = last.get("verification")
    # A native D result may omit the adapter's source tag. _anomaly validates
    # the entire partition before any metrics are published.
    native = data.get("source") is None and all(isinstance(data.get(key), list) for key in _SPLIT_LISTS)
    return (record.get("source") == "upload" and bool(request.get("dataset_id"))
            and isinstance(label, str) and bool(label.strip()) and label != "row_id"
            and (data.get("source") == "D" or native) and data.get("verified") is True
            and data.get("status") == "succeeded" and isinstance(data.get("metrics"), dict)
            and last.get("tool") == "run_anomaly" and last.get("status") == "verified"
            and (last.get("params") or {}).get("label_column") == label
            and confirmed(verdict) and verdict["checks"].get("metric_scope") is True)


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
    truth = all(v is True for v in flags) if flags else _verified_label(record, data)
    scope = {**record["request"], "task_id": record["task_id"]}
    return {**_anomaly(data, metrics, truth, record.get("profile") or {}, scope), "has_ground_truth": truth}
