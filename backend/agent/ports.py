"""A 与组员的交接边界。真实实现由 main.py 注入，控制器不依赖 mocks 包。"""

from collections.abc import Callable
from dataclasses import dataclass

from agent.tabular import Table


@dataclass(frozen=True)
class Modules:
    list_cases: Callable
    load_dataset: Callable
    profile_dataframe: Callable
    run_rule_checks: Callable
    prepare_completion: Callable
    run_completion: Callable
    prepare_anomaly: Callable
    run_anomaly: Callable
    verify_result: Callable
    render_report: Callable
    source: str = "mock"
    integrated: bool = False
    export_table: Table | None = None
