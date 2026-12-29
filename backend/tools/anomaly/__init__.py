"""D 岗对外提供的异常检测函数。"""

from .detectors import run_anomaly
from .features import prepare_features
from .pipeline import aggregate_results, run_auto, run_detection
from .profile import profile_frame
from .report import detect_for_a, format_anomaly_result
from .selector import build_detection_plan, get_applicable_detectors
from .semantic import run_semantic

__all__ = [
           "aggregate_results",
           "build_detection_plan",
           "detect_for_a",
           "format_anomaly_result",
           "get_applicable_detectors",
           "prepare_features",
           "profile_frame",
           "run_anomaly",
           "run_auto",
           "run_detection",
           "run_semantic",
]
