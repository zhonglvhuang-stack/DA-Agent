"""对已确认的数值特征进行离群评分。"""

import math
from time import perf_counter

import numpy as np
from pyod.models.iforest import IForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import RobustScaler

from .features import validate_row_ids

MIN_ROWS = 10  # 本项目首版保护值，非算法理论下限。


def checked_params(params: dict) -> dict:
    """输入单算法参数字典，输出补齐默认值并通过校验的配置。"""
    if not isinstance(params, dict):
        raise TypeError("params 必须是字典")
    method = params.get("method")
    if method in ("iforest", "lof"):
        extra = {"seed": 42} if method == "iforest" else {"neighbors": 20}
        config = {"method": method, "contamination": 0.05, **extra}
        config.update(params)
        rate = config["contamination"]
        if type(rate) not in (float, int) or not 0 < rate <= 0.5:
            raise ValueError("contamination 必须在 (0, 0.5] 内")
        seed = config.get("seed", 42)
        if type(seed) is not int or not 0 <= seed < 2**32:
            raise ValueError("seed 必须是 32 位无符号整数")
        k = config.get("neighbors", 20)
        if type(k) is not int or k < 2:
            raise ValueError("neighbors 必须是至少为 2 的整数")
        allowed = {"method", "contamination", *extra}
    elif method == "zscore":
        config = {"method": method, "threshold": 3.0, **params}
        cutoff = config["threshold"]
        if type(cutoff) not in (int, float) or not math.isfinite(cutoff) or cutoff <= 0:
            raise ValueError("threshold 必须是正的有限数值")
        allowed = {"method", "threshold"}
    else:
        raise ValueError("仅支持 zscore、iforest 或 lof")
    if params.keys() - allowed:
        raise ValueError("存在未允许的算法参数")
    return config


def absolute_z_scores(matrix):
    """输入数值特征矩阵，输出逐列标准化后的绝对偏差。
    逐字段标准化偏差，供行评分和复核时定位字段使用。"""
    return np.abs((matrix - matrix.mean(axis=0)) / matrix.std(axis=0))


def run_anomaly(X, row_ids, params) -> dict:
    """输入特征矩阵、行号和单算法配置，输出逐行分数、阈值与异常标记。
    仅做预测，不接收真值。错误输入抛出 ValueError，由调用方决定任务状态。"""
    config = checked_params(params)
    validate_row_ids(row_ids)
    matrix = np.asarray(X)
    if matrix.ndim != 2 or matrix.shape[1] == 0 or matrix.dtype.kind not in "iuf":
        raise ValueError("X 必须是非空二维数值矩阵")
    if len(matrix) != len(row_ids) or len(matrix) < MIN_ROWS:
        raise ValueError(f"行标识数量须匹配样本数，且至少需要 {MIN_ROWS} 行")
    matrix = matrix.astype(float, copy=False)
    if not np.isfinite(matrix).all() or (np.ptp(matrix, axis=0) == 0).any():
        raise ValueError("请先处理 NaN、Inf 和常数列")

    start = perf_counter()
    method = config["method"]
    if method == "iforest":
        model = IForest(contamination=config["contamination"], random_state=config["seed"])
        model.fit(matrix)
        scores, labels = model.decision_scores_, model.labels_
        threshold = float(model.threshold_)
    elif method == "lof":
        if config["neighbors"] >= len(matrix):
            raise ValueError("neighbors 必须小于样本数")
        model = LocalOutlierFactor(n_neighbors=config["neighbors"],
                                   contamination=config["contamination"])
        model.fit(RobustScaler().fit_transform(matrix))
        scores = -model.negative_outlier_factor_
        threshold = -float(model.offset_)
        labels = (scores > threshold).astype(int)
    else:
        scores = absolute_z_scores(matrix).max(axis=1)
        threshold = float(config["threshold"])
        labels = (scores > threshold).astype(int)

    rows = [{"row_id": key, "score": float(score), "label": int(label)}
            for key, score, label in zip(row_ids, scores, labels, strict=True)]
    return {
        "status": "succeeded", "method": method, "parameters": config,
        "threshold": threshold, "higher_is_more_anomalous": True,
        "rows": rows, "flagged_count": int(labels.sum()),
        "flagged_ratio": float(labels.mean()), "metrics": None,
        "runtime_seconds": perf_counter() - start,
        "recommendation": "可疑记录需人工复核，不自动删除或修改原始数据。",
    }
