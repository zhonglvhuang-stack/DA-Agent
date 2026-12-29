"""特征白名单与原始记录映射。原表始终只读。"""

import numpy as np
import pandas as pd

from agent.tabular import reserved_role


def validate_row_ids(row_ids):
    """输入行标识序列，输出合法时无返回值，空值或重复时抛出异常。"""
    if not isinstance(row_ids, (list, tuple)) or not row_ids:
        raise ValueError("row_ids 必须是非空列表")
    if any(type(key) not in (int, str) or not str(key).strip() for key in row_ids):
        raise ValueError("row_id 必须是非空字符串或整数")
    if len(set(row_ids)) != len(row_ids):
        raise ValueError("row_id 重复，无法定位唯一记录")


def prepare_features(frame: pd.DataFrame, columns: list[str]) -> dict:
    """输入数据表和特征列名，输出特征矩阵、行号及丢列和填补记录。
    显式选列，按列中位数填补，返回与原表同序的矩阵和预处理说明。"""
    if not frame.columns.is_unique or "row_id" not in frame:
        raise ValueError("需要唯一列名和原始 row_id 列")
    ids = frame["row_id"].tolist()
    validate_row_ids(ids)
    if not columns or len(set(columns)) != len(columns):
        raise ValueError("必须指定非空且不重复的特征列")

    selected, dropped, filled = {}, {}, {}
    for name in columns:
        if reserved_role(name):
            raise ValueError(f"不可使用标识或标签作为特征：{name}")
        if name not in frame:
            raise ValueError(f"缺少特征列：{name}")
        if frame[name].dtype.kind not in "iuf":
            raise ValueError(f"特征必须为数值列：{name}")
        values = frame[name].to_numpy(dtype=float, na_value=np.nan, copy=True)
        valid = np.isfinite(values)
        if not valid.any():
            dropped[name] = "无有效数值"
        elif np.ptp(values[valid]) == 0:
            dropped[name] = "常数列"
        else:
            selected[name] = values
            if not valid.all():
                filled[name] = {"count": int((~valid).sum()),
                                "median": float(np.median(values[valid]))}

    if not selected:
        raise ValueError("没有可用于检测的有效特征")
    X = np.column_stack(list(selected.values()))
    missing = ~np.isfinite(X)
    if missing.all(axis=1).any():
        raise ValueError("存在整行无有效特征的记录，请人工复核")
    for col, name in enumerate(selected):
        if name in filled:
            X[missing[:, col], col] = filled[name]["median"]
    return {"X": X, "row_ids": ids, "columns": list(selected),
            "dropped": dropped, "imputed": filled}
