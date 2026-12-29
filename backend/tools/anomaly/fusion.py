"""融合行级证据。同一类方法重复命中只算一次，弱线索保留在 review 中。"""

import numpy as np
import pandas as pd

FAMILIES = {
    "mad": "marginal", "iqr": "marginal", "group_mad": "marginal", "group_iqr": "marginal",
    "rolling_mad": "temporal", "iforest": "isolation", "lof": "density",
    "relation": "identity", "aggregate_sum": "identity", "residual": "residual",
}


def fuse(rows, methods):
    """输入是已执行的检测证据。仅确定处理优先级，不输出错误概率。"""
    blank = pd.Series(False, index=rows.index)
    rule, relation, extreme = blank.copy(), blank.copy(), blank.copy()
    votes = {}
    for name, spec in methods.items():
        hit = rows[f"flag_{name}"]
        kind, cfg = spec["kind"], spec["params"]
        if spec["category"] == "rule":
            rule |= hit
            continue
        if spec["category"] != "statistical" or kind not in FAMILIES:
            continue
        family = FAMILIES[kind]
        votes[family] = votes.get(family, blank) | hit
        if (kind in ("relation", "aggregate_sum")
                and min(cfg["fit_support"], cfg["validation_support"]) >= .8):
            relation |= hit
        if kind in ("mad", "group_mad", "rolling_mad"):
            extreme |= hit & rows[f"{name}_score"].ge(5)
    support = sum((v.astype(int) for v in votes.values()), start=blank.astype(int))
    reason = np.select([rule, relation, support.ge(2), extreme, rows.review],
                       ["rule", "relation", "consensus", "extreme", "review"], default="none")
    return pd.DataFrame({"support": support, "alert": rule | relation | support.ge(2) | extreme,
                         "priority_reason": reason}, index=rows.index)
