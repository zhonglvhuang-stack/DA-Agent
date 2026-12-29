"""检测器注册表。每个检测器仅处理一种可复用的统计量或约束，保持原行序。"""

from hashlib import sha256

import numpy as np
import pandas as pd

from .detectors import run_anomaly
from .features import prepare_features
from .profile import numeric, parse_times


def score_digest(scores):
    """输入分数序列，输出统一数值格式后的摘要。"""
    return sha256(np.asarray(scores, dtype="<f8").tobytes()).hexdigest()


def _result(name, valid, flagged, evidence=None, **details):
    """输入方法名、有效性、异常标记及证据，输出逐行表和方法详情。"""
    table = pd.DataFrame(index=valid.index) if evidence is None else evidence
    table[f"eligible_{name}"] = valid.fillna(False).astype(bool)
    table[f"flag_{name}"] = (valid & flagged).fillna(False).astype(bool)
    details.update(eligible=int(table[f"eligible_{name}"].sum()), flagged=int(table[f"flag_{name}"].sum()))
    return table, details


def _best(name, scores, cutoff, evidence=None, **details):
    """输入各列分数和阈值，输出按行选择最高分后的异常表和日志。"""
    best = scores.max(axis=1)
    if evidence is None:
        evidence = pd.DataFrame(index=scores.index)
    evidence[f"{name}_score"] = best
    evidence[f"{name}_field"] = scores.fillna(-1).idxmax(axis=1).where(best.notna(), "")
    return _result(name, best.notna(), best.gt(cutoff), evidence, **details)


def _missing(frame, ref, plan, name, kind, cfg):
    """输入原表与缺失检测配置，输出逐行缺失标记和字段证据。"""
    columns = cfg["columns"]
    absent = frame[columns].replace([np.inf, -np.inf], np.nan).isna()
    evidence = pd.DataFrame(index=frame.index)
    evidence["missing_fields"] = ["|".join(absent.columns[mask]) for mask in absent.to_numpy()]
    models = plan["model_features"] if "iforest" in plan["methods"] else []
    missing = [[c for c in absent.columns[mask] if c in models] for mask in absent.to_numpy()]
    evidence["imputed_fields"] = ["|".join(cols) if len(cols) < len(models) else "" for cols in missing]
    return _result(name, frame.row_id.notna(), absent.any(axis=1), evidence)


def _stat_values(frame, fields, plan):
    """输入数据表、字段与统计计划，输出用于统计检测的数值表。"""
    values = numeric(frame, fields)
    for col, scale in plan["log_scales"].items():
        if col in values:
            values[col] = np.log1p(values[col] / scale)
    return values


def _robust(frame, ref, plan, name, kind, cfg):
    """输入原表和稳健偏差配置，输出异常分数、标记及跳过的列。"""
    values = _stat_values(frame, plan["features"], plan)
    if kind == "iqr":
        low, high = values.quantile(.25), values.quantile(.75)
        scale = high - low
        delta = np.maximum(values - high, low - values).clip(lower=0)
        cutoff = cfg["multiplier"]
        stats = {"q1": low.to_dict(), "q3": high.to_dict()}
    else:
        med = values.median()
        delta = (values - med).abs() * .67448975
        scale = (values - med).abs().median()
        cutoff = cfg["cutoff"]
        stats = {"median": med.to_dict()}
    valid = scale.gt(0) & values.count().ge(10)
    return _best(name, delta / scale.where(valid), cutoff,
                 skipped_fields=scale.index[~valid].tolist(), scale=scale[valid].to_dict(), **stats)


def _model(frame, ref, plan, name, kind, cfg):
    """输入原表与模型参数，输出基于模型分数的标记和阈值记录。"""
    from ..verifier import verify_result

    fields = plan["model_features"]
    ok = numeric(frame, fields).notna().any(axis=1)
    data = prepare_features(frame.loc[ok], fields)
    params = {"method": kind, **{k: v for k, v in cfg.items() if k != "fence"}}
    context = {"mode": "anomaly", "row_ids": frame.loc[ok, "row_id"].tolist(), "params": params}
    output = run_anomaly(data["X"], data["row_ids"], params)
    verdict = verify_result(context, output)
    if not verdict["passed"]:
        raise ValueError(f"{kind} 底层结果未通过验证 {verdict['reason']}")
    scores = pd.Series([r["score"] for r in output["rows"]], index=frame.index[ok])
    q1, q3 = scores.quantile([.25, .75])
    cutoff = float(q3 + cfg["fence"] * (q3 - q1))
    evidence = scores.reindex(frame.index).to_frame(f"{name}_score")
    # 尺度退化时不强制输出固定数量的可疑记录。
    return _result(name, ok & bool(q3 > q1), evidence[f"{name}_score"].gt(cutoff), evidence,
                   threshold=cutoff, parameters=output["parameters"], verification=verdict,
                   score_sha256=score_digest(scores), imputed=data["imputed"])


def _rare(frame, ref, plan, name, kind, cfg):
    """输入原表和类别频率配置，输出稀有值标记和频率证据。"""
    frequencies = pd.DataFrame(index=frame.index)
    within_limit = pd.DataFrame(index=frame.index)
    for col in cfg["columns"]:
        s = frame[col]
        counts = s.map(s.value_counts()).astype(float)
        frequencies[col] = counts / max(1, s.count())
        within_limit[col] = counts <= cfg["max_count"]
    freq = frequencies.where(within_limit).min(axis=1).fillna(frequencies.min(axis=1))
    evidence = freq.to_frame("min_frequency")
    evidence["rare_field"] = frequencies.eq(freq, axis=0).idxmax(axis=1).where(freq.notna(), "")
    evidence["rare_count_limit_met"] = within_limit.any(axis=1)
    return _result(name, freq.notna(), freq.lt(cfg["rate"]) & evidence.rare_count_limit_met, evidence)


def _group(frame, ref, plan, name, kind, cfg):
    """输入原表和分组配置，输出组内异常标记与分数。"""
    keys = [frame[k] for k in cfg["keys"]]
    evidence = pd.DataFrame(index=frame.index)
    if cfg["width"]:
        base = keys[0]
        if cfg["min_exclusive"] is not None:
            base = base.where(base.gt(cfg["min_exclusive"]))
        bucket = np.floor((base / cfg["width"]).round(8)) * cfg["width"]
        evidence["group_bin"] = bucket
        keys = [bucket]
    scores = pd.DataFrame(index=frame.index)
    for i, (col, values) in enumerate(_stat_values(frame, cfg["columns"], plan).items()):
        grouped = values.groupby(keys, observed=True)
        count = grouped.transform("count")
        if kind == "group_mad":
            center = grouped.transform("median")
            delta = (values - center).abs()
            scale = delta.groupby(keys, observed=True).transform("median")
            distance = delta * .67448975
        else:
            lo = grouped.transform("quantile", q=.25)
            hi = grouped.transform("quantile", q=.75)
            center = (lo + hi) / 2
            scale = hi - lo
            distance = np.maximum(values - hi, lo - values).clip(lower=0)
        valid = (count >= cfg["min_group"]) & scale.gt(0)
        score = distance / scale.where(valid)
        wins = score.notna() if not i else score > scores.max(axis=1).fillna(-1)
        for key, series in (("group_size", count), ("group_center", center), ("group_scale", scale)):
            if i == 0:
                evidence[key] = series
            else:
                evidence[key] = evidence[key].mask(wins, series)
        scores[col] = score
    return _best(name, scores, cfg["cutoff"], evidence)


def _constraint(frame, ref, plan, name, kind, cfg):
    """输入原表和约束条件，输出违反约束的标记与偏差。"""
    values = numeric(frame, cfg["columns"])
    ok = values.notna().all(axis=1)
    op = cfg["op"]
    if op == "positive":
        return _result(name, ok, values.le(0).any(axis=1))
    actual = numeric(frame, [cfg["target"]]).iloc[:, 0]
    ok &= actual.notna()
    if op == "ratio_sum":
        ok &= values.gt(0).all(axis=1)
        expected = values.iloc[:, 0] / (values.iloc[:, 1] + values.iloc[:, 2]).where(ok)
    elif op == "sum":
        expected = values.sum(axis=1)
    elif op == "product":
        expected = values.prod(axis=1)
    elif op == "scale":
        expected = values.iloc[:, 0]
    else:
        raise ValueError("不支持的运算符")
    expected = expected.where(ok) * cfg["factor"]
    gap = (actual - expected).abs().round(8)
    evidence = pd.DataFrame({f"expected_{name}": expected, f"gap_{name}": gap})
    return _result(name, ok, gap.gt(cfg["tolerance"]), evidence)


def _relation(frame, ref, plan, name, kind, cfg):
    """输入原表和字段关系，输出逐行关系异常标记及证据。"""
    fields = numeric(frame, cfg["columns"])
    actual = numeric(frame, [cfg["target"]])[cfg["target"]]
    x = fields.iloc[:, 0]
    with np.errstate(over="ignore", invalid="ignore"):
        if cfg["op"] == "sum":
            expected = x + fields.iloc[:, 1]
        elif cfg["op"] == "product":
            expected = x * fields.iloc[:, 1]
        else:
            expected = x * cfg["factor"] + cfg.get("intercept", 0)
        gap = (actual - expected).abs()
    ok = np.isfinite(gap)
    evidence = pd.DataFrame({f"expected_{name}": expected.where(ok), f"gap_{name}": gap.where(ok)})
    if kind == "residual":
        score = gap / cfg["scale"]
        ok &= np.isfinite(score)
        evidence[f"{name}_score"] = score.where(ok)
        return _result(name, ok, score.gt(cfg["cutoff"]), evidence)
    limit = cfg["atol"] + cfg["rtol"] * expected.abs()
    return _result(name, ok, gap.gt(limit), evidence)


def _aggregate(frame, ref, plan, name, kind, cfg):
    """输入原表、对照表与聚合配置，输出汇总差异和异常标记。"""
    keys = cfg["keys"]
    if frame.duplicated(keys).any() or frame[keys].isna().any().any() or ref[keys].isna().any().any():
        raise ValueError("汇总键须非空且主表唯一")
    values = numeric(ref, [cfg["value"]]).iloc[:, 0]
    totals = values.groupby([ref[k] for k in keys], observed=True).agg(["size", "count", "sum"])
    mapped = totals.reindex(frame.set_index(keys).index).set_axis(frame.index)
    actual = numeric(frame, [cfg["target"]]).iloc[:, 0]
    ok = mapped["size"].eq(mapped["count"]) & actual.notna()
    if cfg["count"] is not None:
        ok &= mapped["size"].eq(cfg["count"])
    if kind == "detail_gap":
        return _result(name, frame.row_id.notna(), ~ok)
    evidence = pd.DataFrame({"detail_rows": mapped["size"], "detail_valid": mapped["count"],
                             "expected_sum": mapped["sum"].where(ok)})
    gap = (actual - mapped["sum"]).abs()
    if "validation_support" in cfg:
        return _result(name, ok, gap.gt(cfg["atol"] + cfg["rtol"] * mapped["sum"].abs()), evidence)
    return _result(name, ok, gap.round(8).gt(cfg["tolerance"]), evidence)


def _axis(frame, cfg):
    """输入数据表与时间配置，输出用于时序检查的数据。"""
    data = frame[cfg["keys"] + ["row_id"]].copy()
    data["__time__"] = parse_times(frame[cfg["column"]], cfg["format"])
    return data


def _cadence(frame, ref, plan, name, kind, cfg):
    """输入时序数据与期望间隔，输出时间间隔异常及证据。"""
    ordered = _axis(frame, cfg).sort_values("__time__")
    groups = ordered.groupby(cfg["keys"], observed=True) if cfg["keys"] else ordered
    evidence = pd.DataFrame(index=frame.index)
    evidence["interval_minutes"] = groups["__time__"].diff().dt.total_seconds() / 60
    evidence["previous_row_id"] = groups["row_id"].shift()
    gap = evidence.interval_minutes
    expected = pd.Series(float(cfg["minutes"]), index=frame.index)
    if "weekdays" in cfg:
        days = cfg["weekdays"]
        steps = {d: min(k for k in range(1, 8) if (d + k) % 7 in days) for d in days}
        expected = ordered["__time__"].dt.day_of_week.shift().map(steps).reindex(frame.index) * 1440
    evidence["expected_minutes"] = expected
    return _result(name, gap.notna(), gap.ne(expected), evidence)


def _context(frame, ref, cfg):
    """输入数据表、参考表与上下文配置，输出对齐后的上下文证据。"""
    keys = cfg["join"]
    left, right = frame[keys].copy(), ref[keys].copy()
    left["__time__"] = parse_times(frame[cfg["column"]], cfg["format"])
    right["__time__"] = parse_times(ref[cfg["ref_time"]], cfg["ref_format"])
    if right.isna().any().any() or right.duplicated().any() or left.isna().any().any():
        raise ValueError("对照键必须有效且对照表唯一")
    lookup = pd.MultiIndex.from_frame(right)
    match = lookup.get_indexer(pd.MultiIndex.from_frame(left))
    evidence = pd.DataFrame(index=frame.index)
    evidence["reference_row_id"] = ref.row_id.astype(object).to_numpy()[match].copy()
    evidence["condition_value"] = numeric(ref, [cfg["condition"]]).iloc[:, 0].to_numpy()[match]
    evidence.loc[match < 0, ["reference_row_id", "condition_value"]] = np.nan
    val = numeric(frame, [cfg["value"]]).iloc[:, 0]
    peers = val.groupby([left[c] for c in left], observed=True)
    evidence["peer_max"] = peers.transform("max")
    evidence["peer_median"] = peers.transform("median")
    evidence["relative_value"] = val / evidence.peer_median.where(
        evidence.condition_value.gt(0) & evidence.peer_median.gt(0))
    return evidence


def _reference(frame, ref, plan, name, kind, cfg):
    """输入数据表与对照配置，输出基于参考数据的异常标记及详情。"""
    context = _context(frame, ref, cfg)
    if kind == "reference_gap":
        return _result(name, frame.row_id.notna(), context.reference_row_id.isna(), context)
    value = numeric(frame, [cfg["value"]]).iloc[:, 0]
    ok = context.condition_value.gt(0) & context.peer_max.gt(0) & value.notna()
    return _result(name, ok, value.eq(0))


def _rolling(frame, ref, plan, name, kind, cfg):
    """输入时序表和窗口配置，输出滚动窗口检测结果与日志。"""
    values = numeric(frame, cfg["columns"])
    if "join" in cfg:
        values[cfg["value"]] = _context(frame, ref, cfg).relative_value
    order = _axis(frame, cfg).sort_values("__time__")
    groups = order.groupby(cfg["keys"], observed=True, sort=False) if cfg["keys"] else [(None, order)]
    centers, scales = [], []
    window = pd.Timedelta(minutes=cfg["minutes"] * cfg["periods"])
    if cfg["increments"]:
        series = values.loc[order.index, cfg["increments"]]
        if cfg["keys"]:
            series = series.groupby([order[k] for k in cfg["keys"]], observed=True)
        values[cfg["increments"]] = series.diff()

    def mad(x):
        """输入数值窗口，输出绝对中位差。"""
        x = x[np.isfinite(x)]
        return np.median(np.abs(x - np.median(x)))

    for _, group in groups:
        history = values.loc[group.index].set_axis(group["__time__"]).rolling(
            window, closed="left", min_periods=cfg["min_history"])
        centers.append(history.median().set_axis(group.index))
        scales.append(history.apply(mad, raw=True).set_axis(group.index))
    med = pd.concat(centers).reindex(frame.index)
    scale = pd.concat(scales).reindex(frame.index)
    scores = .67448975 * (values - med).abs() / scale.where(scale.gt(1e-9))
    result, log = _best(name, scores, cfg["cutoff"])
    choice = scores.fillna(-1).to_numpy().argmax(axis=1)
    for key, data in (("history_median", med), ("history_mad", scale)):
        result[key] = data.to_numpy()[np.arange(len(frame)), choice]
    return result, log


DETECTORS = {"missing": _missing, "rare": _rare, "iqr": _robust, "mad": _robust,
             "relation": _relation, "residual": _relation,
             "iforest": _model, "lof": _model, "constraint": _constraint,
             "group_mad": _group, "group_iqr": _group, "aggregate_sum": _aggregate,
             "detail_gap": _aggregate,
             "cadence": _cadence, "reference_gap": _reference, "peer_zero": _reference,
             "rolling_mad": _rolling}


def evaluate_method(frame, reference, plan, name):
    """输入原表、对照表、计划和方法名，输出该方法的结果与详情。"""
    spec = plan["methods"][name]
    kind = spec["kind"]
    if kind not in DETECTORS:
        raise ValueError("检测器不在允许列表中")
    return DETECTORS[kind](frame, reference, plan, name, kind, spec["params"])


def execute(frame, plan, reference=None):
    """输入原表、计划和可选对照表，输出合并的逐行结果和方法日志。"""
    parts = [frame[["row_id"]].copy()]
    logs = {}
    for name in plan["methods"]:
        evidence, logs[name] = evaluate_method(frame, reference, plan, name)
        parts.append(evidence)
    return pd.concat(parts, axis=1, verify_integrity=True), logs
