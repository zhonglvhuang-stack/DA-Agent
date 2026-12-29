"""普通数值表的候选复核策略。检测和调度均不需要外部标签。"""

import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeRegressor

from .profile import numeric


def _scale(x):
    """输入特征矩阵，输出各列中位数与稳健尺度。
    保留较宽的一侧，减少偏态分布、四舍五入以及重复值造成的虚高分数。"""
    lo, q1, mid, q3, hi = np.nanpercentile(x, [20, 25, 50, 75, 80], axis=0)
    return mid, np.maximum.reduce([(q3 - q1) / 1.349, (hi - mid) / .8416, (mid - lo) / .8416])


def _transform(x):
    # 每折单独估计中心、尺度和变换。目标列的缺失值不填充。
    """输入特征矩阵，输出各列偏态变换使用的单位。"""
    q1, mid, q3 = np.nanpercentile(x, [25, 50, 75], axis=0)
    skew = (np.nanmin(x, axis=0) >= 0) & (q3 - mid > 2 * (mid - q1)) & (q3 > mid)
    return np.where(skew, np.where(mid > 0, mid, q3), 0.)


def _apply(x, units):
    """输入数值和变换单位，输出变换后的矩阵。"""
    z = x.copy()
    use = units > 0
    z[:, use] = np.log1p(np.maximum(0, z[:, use]) / units[use])
    return z


def _ridge(x, y, test):
    """输入训练特征、目标与测试特征，输出岭回归预测值。
    带 Huber 权重的岭回归。常数项免罚，大残差逐步降权。"""
    design = np.column_stack((np.ones(len(x)), x))
    penalty = np.eye(design.shape[1]) * len(x) * .02
    penalty[0, 0] = 0
    weights = np.ones(len(x))
    for _ in range(4):
        left = design.T * weights
        coef = np.linalg.solve(left @ design + penalty, left @ y)
        diff = np.abs(y - design @ coef)
        weights = np.minimum(1., (2 * np.median(diff) + 1e-6) / np.maximum(diff, 1e-8))
    return test @ coef[1:] + coef[0]


def _predict(x, cols):
    """输入特征矩阵和列名，输出选定预测及模型说明。
    每一行仅用另外两折拟合出的模型预测。与训练折中位数基线配对比较。"""
    folds = np.arange(len(x)) % 3
    np.random.default_rng(417).shuffle(folds)
    names = ("ridge", "tree")
    predictions = np.full((2,) + x.shape, np.nan)
    ratios = np.full((2, 3, len(cols)), np.nan)
    for fold in range(3):
        train = x[folds != fold]
        test = x[folds == fold]
        units = _transform(train)
        fitted = _apply(train, units)
        mid, width = _scale(fitted)
        usable = np.isfinite(width) & (width > 0)
        width = np.where(usable, width, 1.)
        a = np.nan_to_num((fitted - mid) / width, nan=0.).clip(-4, 4)
        b = np.nan_to_num((_apply(test, units) - mid) / width, nan=0.).clip(-4, 4)
        for j in range(len(cols)):
            predictors = usable.copy()
            predictors[j] = False
            ok = np.isfinite(train[:, j])
            valid = np.isfinite(test[:, j])
            # 少档位量表可作为预测信息，直接用连续残差给这类目标评分不稳定。
            if (not usable[j] or not predictors.any() or ok.sum() < 60 or valid.sum() < 25
                    or np.unique(train[ok, j]).size < 12):
                continue
            features = a[ok][:, predictors]
            target = a[ok, j]
            query = b[:, predictors]
            tree = DecisionTreeRegressor(max_depth=4, min_samples_leaf=max(15, int(ok.sum()) // 30),
                                         random_state=417)
            outputs = (_ridge(features, target, query), tree.fit(features, target).predict(query))
            baseline = np.nanquantile(np.abs(test[:, j] - np.nanmedian(train[:, j])), .65)
            if not baseline > 0:
                continue
            for i, values in enumerate(outputs):
                y = values.clip(-4, 4) * width[j] + mid[j]
                if units[j]:
                    y = np.expm1(np.maximum(0, y)) * units[j]
                predictions[i, folds == fold, j] = y
                ratios[i, fold, j] = np.nanquantile(np.abs(test[:, j] - y), .65) / baseline
    chosen = np.full_like(x, np.nan)
    info = {}
    for j, col in enumerate(cols):
        options = {name: r.tolist() for name, r in zip(names, ratios[:, :, j]) if np.isfinite(r).all()}
        accepted = [k for k, r in options.items() if np.mean(r) <= .85 and max(r) <= 1.
                    and sum(v < .9 for v in r) >= 2]
        best = min(accepted, key=lambda k: np.mean(options[k]), default=None)
        info[col] = {"error_ratios": options, "selected": best}
        if best:
            chosen[:, j] = predictions[names.index(best), :, j]
    return chosen, info


def _peak(values, cols, cutoff, models=None):
    """输入逐列数值、阈值与模型信息，输出逐列分数表和尾部界限。"""
    z = np.zeros_like(values)
    limits = {}
    for j in range(len(cols)):
        v = values[:, j]
        if np.isfinite(v).sum() < 60:
            continue
        mid, width = _scale(v)
        if np.isfinite(width) and width > 0:
            standardized = np.abs(v - mid) / width
            q75, q90 = np.nanpercentile(standardized, [75, 90])
            # 尾部扩张时，不能把中间部分的拟合精度外推到整列。
            fence = max(cutoff, q90 + 2.5 * (q90 - q75))
            if models is not None:
                m = models[cols[j]]
                ratio = np.mean(m["error_ratios"][m["selected"]])
                fence *= max(1., ratio / .65)
            limits[cols[j]] = float(fence)
            z[:, j] = standardized / fence
    return pd.DataFrame(z, columns=cols).fillna(0.), limits


def _fence(s):
    """输入数值序列，输出依据四分位距缩放的非负分数。"""
    q1, mid, q3 = s.quantile([.25, .5, .75])
    if not q3 > q1:
        return pd.Series(0., index=s.index)
    return ((s - mid) / (q3 + 3 * (q3 - q1) - mid)).clip(lower=0).fillna(0.)


def _fuse(evidence, conditional):
    # 同一族内取最大值。强单证据可单独通过，中等信号允许跨族相互补充。
    """输入逐行证据和条件分数，输出融合后的复核排序分数。"""
    signals = evidence[["tail", "isolation", "density"]].copy()
    if conditional:
        signals["conditional"] = evidence.conditional
    top = np.sort(signals.to_numpy(), axis=1)
    strong = signals.mul({"tail": 1., "isolation": .75, "density": .8,
                          **({"conditional": 1.} if conditional else {})}, axis=1).max(axis=1)
    combined = np.maximum(strong, .6 * top[:, -1] + .55 * top[:, -2])
    return combined.clip(upper=9.).where(~evidence.protected, 10.)


def rank_candidates(frame, rows, plan):
    """输入数据表、检测结果与计划，输出重排结果和模型参数记录。
    仅对样本充分的普通表增加评分。声明规则、时间和对照表检查保留原优先级。"""
    frame, rows = frame.reset_index(drop=True), rows.reset_index(drop=True)
    if not frame.row_id.equals(rows.row_id):
        raise ValueError("输入表和检测证据的行不一致")
    methods = plan["methods"]
    profile = plan["profile"]
    cols = [c for c in plan["features"] if profile[c]["role"] == "measure"
            and profile[c]["valid"] >= .8 * len(frame) and profile[c]["unique"] >= 8]
    out = pd.DataFrame({"row_id": rows.row_id, "baseline_alert": rows.alert})
    if (len(frame) < 120 or not 1 <= len(cols) <= 24 or
            any(m["kind"] in {"constraint", "cadence", "aggregate_sum"} for m in methods.values())):
        out["score"] = rows.alert.astype(float)
        out["alert"] = out["without_conditional"] = rows.alert
        out["review"] = rows.review
        return out, {"fallback": "样本量、维数或专用规则适用范围以外，沿用原策略"}
    data = numeric(frame, cols).to_numpy()
    expected, models = _predict(data, cols)
    # 在原始量纲验证预测能力，评分时允许对右偏列压缩。绝不使用缺失的原值作真值。
    units = _transform(data)
    scaled = _apply(data, units)
    residuals = scaled - _apply(expected, units)
    tail, tail_limits = _peak(scaled, cols, 3.5)
    conditional, residual_limits = _peak(residuals, cols, 3.25, models)
    out["tail_field"] = tail.idxmax(axis=1).where(tail.max(axis=1) > 0, "")
    out["tail"] = tail.max(axis=1)
    out["conditional"] = conditional.max(axis=1)
    out["conditional_field"] = conditional.idxmax(axis=1).where(out.conditional > 0, "")
    out["expected"] = pd.Series(expected[np.arange(len(out)), conditional.to_numpy().argmax(axis=1)]).where(
        out.conditional > 0)
    out["protected"] = rows.rule | rows.priority_reason.eq("relation")
    out["isolation"] = out["density"] = 0.
    for k, spec in methods.items():
        kind = spec["kind"]
        if kind in {"iforest", "lof"}:
            out["isolation" if kind == "iforest" else "density"] = _fence(rows[k + "_score"])
        elif kind in {"group_mad", "group_iqr", "iqr", "mad"}:
            # 未经分布校准的分组极值只作有限补充，避免组内尺度极小造成一票通过。
            signal = _fence(rows[k + "_score"]).clip(upper=.95)
            out["tail_field"] = out.tail_field.where(out["tail"] >= signal, rows[k + "_field"])
            out["tail"] = np.maximum(out["tail"], signal)
    out["without_conditional"] = _fuse(out, False).ge(1.)
    out["score"] = _fuse(out, True)
    out["primary_signal"] = out[["tail", "conditional", "isolation", "density"]].idxmax(axis=1)
    out.loc[out.protected, "primary_signal"] = "rule_or_relation"
    out.loc[out.score.eq(0), "primary_signal"] = "none"
    out["alert"] = out.score.ge(1.)
    out["review"] = rows.review | out.alert
    return out, {"columns": cols, "models": models, "folds": 3, "seed": 417,
                 "tail_limits": tail_limits, "residual_limits": residual_limits,
                 "log_units": dict(zip(cols, units.tolist()))}


def run_adaptive(frame, *, reference=None, schema=None, numeric_columns=()):
    """输入原始表和可选参考数据，输出含自适应排序的检测结果。
    实验性增量复核。原 run_auto 结果保持不变，候选结果单独放在 adaptive 中。"""
    from .pipeline import run_auto

    result = run_auto(frame, reference=reference, schema=schema, numeric_columns=numeric_columns)
    if result["status"] != "succeeded":
        return result
    rows, log = rank_candidates(frame, result["rows"], result["plan"])
    replay, check = rank_candidates(frame, result["rows"], result["plan"])
    if (log != check or not rows.equals(replay) or (rows.alert & ~rows.review).any()
            or not np.isfinite(rows.score).all() or not rows.alert.equals(rows.score.ge(1.))):
        raise ValueError("自适应排序的行映射、分数或重放不一致")
    result["adaptive"] = {"rows": rows, "log": log, "verified": True,
                          "counts": {"alert": int(rows.alert.sum()), "review": int(rows.review.sum())}}
    return result
