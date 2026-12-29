"""在当前输入内发现候选关系。发现集与验证集不重叠，不读标签或案例信息。"""

from itertools import combinations

import numpy as np

from .profile import numeric, profile_frame

MAX_FIELDS = 20
MAX_FORMULAS = 8
ATOL, RTOL = 1e-8, 1e-6


def _split(size):
    # 有界的候选筛选开销。实际出分仍覆盖每一条有效记录。
    """输入样本数量，输出训练集与检验集的索引。"""
    order = np.random.default_rng(319).permutation(size)[:1536]
    return order[len(order) // 3:], order[:len(order) // 3]


def _support(actual, expected, train, test, minimum=.8):
    """输入实际值、估计值和分组索引，输出关系支持度统计及误差容限。"""
    stats = {}
    for label, subset, required in (("fit", train, 40), ("validation", test, 20)):
        a, b = actual[subset], expected[subset]
        ok = np.isfinite(a) & np.isfinite(b)
        n = int(ok.sum())
        if n < max(required, len(subset) * .6):
            return
        hits = ok & np.isclose(a, b, atol=ATOL, rtol=RTOL)
        ratio = float(hits.sum() / n)
        if ratio < minimum or np.unique(a[hits]).size < 8:
            return
        stats[label + "_n"] = n
        stats[label + "_support"] = ratio
    return dict(**stats, atol=ATOL, rtol=RTOL)


def _pair(x, y, train, test):
    """输入两列观测值和分组索引，输出可用关系或拟合残差模型。
    拟合稳健直线。先试固定倍数，再要求两侧的典型预测误差均明显小于常数基线。"""
    keep = train[np.isfinite(x[train]) & np.isfinite(y[train])]
    if len(keep) < max(40, .6 * len(train)):
        return
    a, b = x[keep], y[keep]
    nz = a != 0
    if nz.sum() >= .5 * len(a):
        factor = float(np.median(b[nz] / a[nz]))
        stats = _support(y, x * factor, train, test)
        if stats:
            return dict(op="scale", factor=factor, **stats)
    if len(keep) < 60:
        return
    # 随机配对斜率的中位数，避免异常值主导普通最小二乘。
    dx, dy = np.diff(a), np.diff(b)
    if np.count_nonzero(dx) < 30:
        return
    slope = float(np.median(dy[dx != 0] / dx[dx != 0]))
    intercept = float(np.median(b - slope * a))
    if not slope or not np.isfinite([slope, intercept]).all():
        return
    valid = test[np.isfinite(x[test]) & np.isfinite(y[test])]
    if len(valid) < max(25, .6 * len(test)):
        return
    error = y - (slope * x + intercept)
    scales, ratios = [], []
    for idx in (keep, valid):
        baseline = np.median(np.abs(y[idx] - np.median(b)))
        dev = np.median(np.abs(error[idx]))
        if not np.isfinite([baseline, dev]).all() or not 0 < dev < .4 * baseline:
            return
        scales.append(float(dev / .67448975))
        ratios.append(float(dev / baseline))
    return {"op": "residual", "factor": slope, "intercept": intercept, "scale": max(scales),
                "cutoff": 4.5, "fit_n": len(keep), "validation_n": len(valid),
                "fit_error_ratio": ratios[0], "validation_error_ratio": ratios[1]}


def discover(frame, columns):
    """输入数据表和候选列，输出筛选后的关系与排除记录。
    双变量倍数、近似线性和三变量加法、乘法。候选先按支持度再按字段排序。"""
    if len(frame) < 60 or len(columns) < 2:
        return [], []
    data = numeric(frame, columns)
    fields = [c for c in columns if data[c].nunique() >= 8]
    fields.sort(key=lambda c: (-data[c].count(), c))
    excluded = fields[MAX_FIELDS:]
    fields = fields[:MAX_FIELDS]
    train, test = _split(len(frame))
    sample = np.concatenate([train, test])
    xs = data[fields].to_numpy()[sample].T
    train, test = np.arange(len(train)), np.arange(len(train), len(sample))
    exact, fits = [], []
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        for i, j in combinations(range(len(fields)), 2):
            spec = _pair(xs[i], xs[j], train, test)
            if spec:
                candidate = dict(columns=[fields[i]], target=fields[j], **spec)
                (fits if spec["op"] == "residual" else exact).append(candidate)
            for op, pred in (("sum", xs[i] + xs[j]), ("product", xs[i] * xs[j])):
                # 一次筛查全部目标，避免为每个三元组创建 DataFrame。
                close = np.isclose(xs[:, train], pred[train], atol=ATOL, rtol=RTOL)
                for k in np.flatnonzero(close.sum(axis=1) >= max(32, .48 * len(train))):
                    if k in (i, j):
                        continue
                    stats = _support(xs[k], pred, train, test)
                    if stats:
                        exact.append(dict(op=op, columns=[fields[i], fields[j]],
                                          target=fields[k], **stats))
    exact.sort(key=lambda x: -min(x["fit_support"], x["validation_support"]))
    fits.sort(key=lambda x: max(x["fit_error_ratio"], x["validation_error_ratio"]))
    # 确切等式已经解释的变量对不重复拟合近似关系。
    covered = [set(r["columns"] + [r["target"]]) for r in exact[:MAX_FORMULAS]]
    fits = [f for f in fits if not any({f["columns"][0], f["target"]} <= g for g in covered)]
    return exact[:MAX_FORMULAS] + fits[:3], excluded


def discover_sum(frame, reference, profile, columns):
    """输入数据表、对照表、画像和候选列，输出最佳求和关系或空值。
    只推断同名键的一对多汇总。要求主键唯一、明细数量稳定、主表覆盖充足。"""
    if len(frame) < 60 or not columns or len(reference) <= len(frame):
        return
    right = profile_frame(reference)
    shared = [k for k in profile if k in frame and k in right and
              profile[k]["role"] not in {"label", "ignore", "constant"} and
              right[k]["role"] not in {"label", "ignore", "constant"}]
    shared.sort(key=lambda k: (profile[k]["role"] not in {"identifier", "time", "entity"}, k))
    shared = shared[:8]
    amounts = [c for c, meta in right.items() if meta["role"] == "measure"][:MAX_FIELDS]
    train, test = _split(len(frame))
    best, score = None, 0
    for items in [*combinations(shared, 1), *combinations(shared, 2)]:
        keys = list(items)
        if (frame.duplicated(keys).any() or frame[keys].isna().any().any()
                or reference[keys].isna().any().any()):
            continue
        index = frame.set_index(keys).index
        groups = [reference[k] for k in keys]
        size = reference.groupby(keys, observed=True).size().reindex(index)
        modes = size.value_counts()
        if modes.empty or modes.index[0] < 2 or modes.iloc[0] < .8 * len(frame):
            continue
        count = int(modes.index[0])
        for c in amounts:
            if c in keys:
                continue
            values = numeric(reference, [c])[c]
            sums = values.groupby(groups, observed=True).sum(min_count=count).reindex(index)
            expected = sums.where(size.eq(count)).to_numpy(float)
            for target in columns[:MAX_FIELDS]:
                if target in keys:
                    continue
                actual = frame[target].to_numpy(dtype=float, na_value=np.nan)
                stats = _support(actual, expected, train, test, minimum=.75)
                if stats and min(stats["fit_support"], stats["validation_support"]) > score:
                    score = min(stats["fit_support"], stats["validation_support"])
                    best = dict(keys=keys, value=c, target=target, count=count, **stats)
    return best
