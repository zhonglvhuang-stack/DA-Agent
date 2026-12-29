"""把 A 岗的结构化语义当作可检验假设。业务确认、原始基线及复核证据独立保留。"""

import numpy as np
import pandas as pd

from .adaptive import _apply, _fuse, _peak, _predict, _transform, run_adaptive
from .profile import numeric
from .relationships import ATOL, RTOL, _split, _support

_LIMITS = {"sum": (2, 8), "product": (2, 2), "upper_bound": (1, 1), "regression": (1, 10)}


def _read(analysis):
    """输入模型分析结果，输出候选关系列表和解析错误说明。"""
    if analysis is None:
        return [], None
    if (not isinstance(analysis, dict) or set(analysis) - {"scenario", "relationships"}
            or not isinstance(analysis.get("scenario", ""), str)
            or not isinstance(analysis.get("relationships"), list)):
        return [], "语义包格式无效"
    if len(analysis["relationships"]) > 32:
        return [], "候选关系超过 32 条"
    return analysis["relationships"], None


def _parse(item, allowed, seen):
    """输入候选关系、允许列及已见关系，输出关系种类、目标和特征列表。"""
    if (not isinstance(item, dict) or set(item) - {"type", "target", "features", "description"}
            or not isinstance(item.get("description", ""), str)):
        raise ValueError("只接收候选关系，禁止注入确认结果、阈值和代码")
    kind, y, xs = item.get("type"), item.get("target"), item.get("features")
    if not isinstance(kind, str) or kind not in _LIMITS:
        raise ValueError("不支持的关系类型")
    lo, hi = _LIMITS[kind]
    if (not isinstance(xs, list) or not lo <= len(xs) <= hi
            or not all(isinstance(k, str) and k in allowed for k in [y, *xs])):
        raise ValueError("字段不存在、受保护、不可比较或操作数数量不符")
    if y in xs or len(set(xs)) != len(xs):
        raise ValueError("禁止自预测或重复字段")
    key = (kind, y, tuple(sorted(xs)))
    if key in seen:
        raise ValueError("重复关系")
    seen.add(key)
    return kind, y, list(key[2])


def _bound(actual, upper, train, valid):
    """输入实测值、上界和数据划分，输出上界关系的验证统计。
    上界假设还须优于打乱配对后的结果，排除仅因量纲悬殊而成立的比较。"""
    info = {}
    for name, idx, n in (("fit", train, 40), ("validation", valid, 20)):
        a, b = actual[idx], upper[idx]
        mask = np.isfinite(a) & np.isfinite(b)
        a, b = a[mask], b[mask]
        if len(a) < max(n, .6 * len(idx)) or min(np.unique(a).size, np.unique(b).size) < 4:
            return
        rate = float(np.mean(a <= b))
        # 所有可能的独立配对中满足该关系的比例，无须随机打乱。
        independent = float(np.searchsorted(np.sort(a), b, side="right").mean() / len(a))
        if rate < .95 or rate - independent < .05:
            return
        info.update({name + "_n": len(a), name + "_support": rate, name + "_null": independent})
    return info


def _identity(data, kind):
    """输入字段数据和关系类型，输出可用位置、预测、偏差标记与证据。"""
    x, y = data[:, :-1], data[:, -1]
    with np.errstate(over="ignore", invalid="ignore"):
        predicted = x.prod(axis=1) if kind == "product" else x.sum(axis=1)
    predicted[~np.isfinite(predicted)] = np.nan
    available = np.isfinite(y) & np.isfinite(predicted)
    train, test = _split(len(y))
    if kind == "upper_bound":
        details = _bound(y, predicted, train, test)
        violation = y > predicted
    else:
        details = _support(y, predicted, train, test)
        violation = ~np.isclose(y, predicted, atol=ATOL, rtol=RTOL)
    if not details:
        raise ValueError("样本不足、跨子集支持不稳定或上界缺乏区分度")
    return available, predicted, (available & violation).astype(float), details


def _regress(data, names):
    """输入字段数据与列名，输出有效行、预期值、强度和模型参数。"""
    complete = np.isfinite(data).all(axis=1)
    if complete.sum() < max(120, .8 * len(data)):
        raise ValueError("联合有效样本不足 120 行或八成")
    x = data[complete]
    target = names[-1]
    predicted, models = _predict(x, names)
    model = models[target]
    if not model["selected"]:
        raise ValueError("三折预测未稳定优于中位数基线")
    units = _transform(x[:, -1:])
    residual = _apply(x[:, -1:], units) - _apply(predicted[:, -1:], units)
    peak, limits = _peak(residual, [target], 3.25, models)
    if target not in limits or not np.isfinite(peak[target]).all():
        raise ValueError("残差尺度退化")
    expected, strength = np.full(len(data), np.nan), np.zeros(len(data))
    expected[complete], strength[complete] = predicted[:, -1], peak[target].to_numpy()
    return complete, expected, strength, {**model, "limit": limits[target], "log_unit": float(units[0])}


def _assess(frame, result, analysis):
    """输入原表、基础检测结果及候选关系，输出关系复核结果、明细、计数与日志。"""
    base = result["adaptive"]["rows"]
    if not frame.row_id.equals(base.row_id):
        raise ValueError("语义分析与原始行错位")
    proposals, invalid = _read(analysis)
    allowed = set(result["plan"]["features"])
    records, seen, columns = [], set(), {"row_id": frame.row_id}
    identity_hit = np.zeros(len(frame), dtype=bool)
    explained = np.zeros(len(frame), dtype=bool)
    peak, matched = np.zeros(len(frame)), np.full(len(frame), np.nan)
    regression_field = np.full(len(frame), "", dtype=object)
    conditional_field = base.get("conditional_field", pd.Series("", index=frame.index))
    for i, item in enumerate(proposals, 1):
        name = f"h{i}"
        entry = {"id": name, "accepted": False}
        records.append(entry)
        try:
            kind, target, features = _parse(item, allowed, seen)
            entry.update(type=kind, target=target, features=features)
            names = [*features, target]
            data = numeric(frame, names).to_numpy()
            if kind == "regression":
                ok, expected, strength, stats = _regress(data, names)
                top = strength > peak
                regression_field[top], peak[top] = target, strength[top]
                same = ok & conditional_field.eq(target).to_numpy()
                matched[same] = np.fmax(matched[same], strength[same])
            else:
                ok, expected, strength, stats = _identity(data, kind)
                identity_hit |= strength >= 1
                if kind in ("sum", "product"):
                    # 已经满足等式的同字段不再因近似回归误差重复升级。
                    explained |= ok & (strength == 0) & conditional_field.isin(names).to_numpy()
        except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
            entry["reason"] = str(exc)
            continue
        flag = ok & (strength >= 1)
        entry.update(accepted=True, eligible=int(ok.sum()), flagged=int(flag.sum()), evidence=stats)
        columns.update({f"eligible_{name}": ok, f"expected_{name}": np.where(ok, expected, np.nan),
                        f"strength_{name}": strength, f"flag_{name}": flag})
    evidence = pd.DataFrame(columns)
    count = sum(r["accepted"] for r in records)
    out = base[["row_id", "score", "alert", "review"]].copy()
    out["algorithm_alert"] = base.alert
    out["identity_hit"] = identity_hit
    out["semantic_field"] = regression_field
    out["semantic_residual"] = peak
    out["explained_by_identity"] = explained
    if count:
        if "conditional" in base:
            # 同一目标的全表和语义回归共用一个通道，避免相关证据双重计票。
            conditional = base.conditional.to_numpy(copy=True)
            both = np.isfinite(matched)
            conditional[both] = (conditional[both] + matched[both]) / 2
            other = regression_field != conditional_field.to_numpy()
            conditional[other] = np.maximum(conditional[other], peak[other])
            conditional[explained & ~other] = 0
            conditional[explained & other] = peak[explained & other]
            out["score"] = _fuse(base.assign(conditional=conditional), True)
        else:
            # 原始业务约束或时序场景的优先行不可因语义补充被降级。
            out["score"] = np.maximum(base.score, np.minimum(9., peak))
        out.loc[identity_hit, "score"] = 10.
        out["alert"] = out.score.ge(1.)
        out["review"] = base.review | out.alert | (peak >= 1.)
    out["change"] = np.select([out.alert & ~base.alert, ~out.alert & base.alert],
                              ["promoted", "retained_for_review"], default="unchanged")
    log = {"accepted": count, "proposed": len(records), "checks": records,
           "fallback": invalid or ("无有效语义，沿用纯算法结果" if not count else None)}
    return {"rows": out, "evidence": evidence, "log": log,
            "counts": {"alert": int(out.alert.sum()), "review": int(out.review.sum())}}


def verify_semantic(frame, result, analysis, candidate):
    """输入原表、基础检测、候选分析和复核结果，输出复算结果是否一致。
    基于已验证的纯算法结果重放语义处理，核对证据、优先级、行序与数量。"""
    if not (result["verification"]["passed"] and result["adaptive"]["verified"]):
        return False
    expected = _assess(frame.reset_index(drop=True), result, analysis)
    return (candidate.get("counts") == expected["counts"] and candidate.get("log") == expected["log"]
            and all(expected[k].equals(candidate.get(k)) for k in ("rows", "evidence"))
            and np.isfinite(expected["rows"].score).all()
            and not (expected["rows"].alert & ~expected["rows"].review).any())


def apply_semantics(frame, result, analysis):
    """输入原表、基础结果和关系建议，输出已验证的关系复核结论。
    对已验证的自适应检测结果应用候选关系，重放验证后返回逐行证据。"""
    frame = frame.reset_index(drop=True)
    proposal = _assess(frame, result, analysis)
    if not verify_semantic(frame, result, analysis, proposal):
        raise ValueError("语义证据、融合分数或行映射验证失败")
    proposal["verified"] = True
    return proposal


def run_semantic(frame, analysis=None, *, reference=None, schema=None, numeric_columns=()):
    """可选 A 岗语义输入。原 run_auto、run_adaptive 输出独立保留，不执行自由文本。"""
    result = run_adaptive(frame, reference=reference, schema=schema, numeric_columns=numeric_columns)
    if result["status"] == "succeeded":
        result["semantic"] = apply_semantics(frame, result, analysis)
    return result
