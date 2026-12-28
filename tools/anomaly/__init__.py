"""D 岗对外提供的异常检测函数。"""

from .detectors import run_anomaly
from .features import prepare_features
from .profile import profile_frame
from .selector import build_detection_plan, get_applicable_detectors
from .pipeline import aggregate_results, run_auto, run_detection
from .semantic import run_semantic
from .report import detect_for_a, format_anomaly_result

__all__ = ["prepare_features", "run_anomaly", "profile_frame", "get_applicable_detectors",
           "build_detection_plan", "run_detection", "aggregate_results", "run_auto", "run_semantic",
           "detect_for_a", "format_anomaly_result"]
