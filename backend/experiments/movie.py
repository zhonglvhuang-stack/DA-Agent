"""只登记公开电影案例，不向任务传入参考答案。"""

from experiments.bridge import load_case
from experiments.pairs import pair_modules

MOVIE = "0abfd232-1e15-4abf-ac9b-d36786828da0"


def movie_cases():
    """输入本地已下载数据目录，输出可供业务入口选择的案例与实现。"""
    try:
        case = load_case("FiveThirtyEight", MOVIE, 2)
    except FileNotFoundError:
        return []
    return [
        (
            {
                "case_id": MOVIE,
                "name": "传记电影 · 双列一致性诊断",
                "source": "benchmark",
                "modes": ["diagnose"],
                "reason": "固定检查 race_known 与 subject_race 的关联",
                "goal": "检查 biopics.csv 中 race_known 和 subject_race 的字段关联一致性，给出数量和复核建议。",
            },
            pair_modules(case),
        )
    ]
