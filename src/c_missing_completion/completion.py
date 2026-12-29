from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
import tensorly as tl
from tensorly.decomposition import parafac


@dataclass
class CompletionResult:
    completed_values: np.ndarray
    imputed_mask: np.ndarray
    report: dict[str, Any]


def _validate_labels(labels: Sequence[Any] | None, expected_length: int, label: str) -> list[Any] | None:
    if labels is None:
        return None
    result = list(labels)
    if len(result) != expected_length:
        raise ValueError(f"{label} length must match the corresponding matrix dimension")
    return result


def complete_missing_values(
    values: np.ndarray,
    *,
    observed_mask: np.ndarray | None = None,
    feature_names: Sequence[str] | None = None,
    row_ids: Sequence[Any] | None = None,
    rank: int = 5,
    random_state: int = 42,
    n_iter_max: int = 250,
) -> CompletionResult:
    """Complete original missing cells in an in-memory numeric matrix.

    ``values`` may contain NaN at missing cells. The model receives only cells
    marked True in ``observed_mask``; values at masked cells are never used.
    The returned report deliberately has no accuracy metrics because real
    missing values have no known ground truth.
    """
    matrix = np.asarray(values, dtype=np.float64)
    if matrix.ndim != 2:
        raise ValueError("values must be a two-dimensional numeric matrix")
    if min(matrix.shape) < 2:
        raise ValueError("matrix must have at least two rows and two columns")

    if observed_mask is None:
        visible = np.isfinite(matrix)
    else:
        visible = np.asarray(observed_mask, dtype=bool)
        if visible.shape != matrix.shape:
            raise ValueError("observed_mask must have the same shape as values")
        if not np.isfinite(matrix[visible]).all():
            raise ValueError("observed cells must contain finite numeric values")

    missing_mask = ~visible
    if not missing_mask.any():
        raise ValueError("input matrix has no missing cells; TensorLy completion was not run")
    if not visible.any(axis=0).all():
        empty_columns = np.flatnonzero(~visible.any(axis=0)).tolist()
        raise ValueError(f"cannot complete entirely missing columns at positions {empty_columns}")
    if not visible.any(axis=1).all():
        empty_rows = np.flatnonzero(~visible.any(axis=1)).tolist()
        raise ValueError(f"cannot complete entirely missing rows at positions {empty_rows}")
    if not 1 <= rank <= min(matrix.shape):
        raise ValueError("rank must be between 1 and the smaller matrix dimension")
    if n_iter_max < 1:
        raise ValueError("n_iter_max must be positive")

    columns = _validate_labels(feature_names, matrix.shape[1], "feature_names")
    rows = _validate_labels(row_ids, matrix.shape[0], "row_ids")
    column_counts = visible.sum(axis=0)
    column_means = np.sum(np.where(visible, matrix, 0.0), axis=0) / column_counts
    centered = np.where(visible, matrix - column_means, 0.0)
    column_scales = np.sqrt(np.sum(centered**2, axis=0) / column_counts)
    column_scales[~np.isfinite(column_scales) | (column_scales == 0)] = 1.0
    standardized = (matrix - column_means) / column_scales
    safe_values = np.where(visible, standardized, 0.0)
    factors = parafac(
        tl.tensor(safe_values, dtype=tl.float64),
        rank=rank,
        mask=tl.tensor(visible, dtype=tl.float64),
        init="random",
        n_iter_max=n_iter_max,
        tol=1e-7,
        random_state=random_state,
        normalize_factors=False,
    )
    predicted = np.asarray(tl.to_numpy(tl.cp_to_tensor(factors)), dtype=np.float64)
    if predicted.shape != matrix.shape:
        raise ValueError("TensorLy returned a matrix with an unexpected shape")
    predicted = predicted * column_scales[np.newaxis, :] + column_means[np.newaxis, :]
    if not np.isfinite(predicted[missing_mask]).all():
        raise ValueError("TensorLy produced non-finite predictions for missing cells")

    completed = matrix.copy()
    completed[missing_mask] = predicted[missing_mask]
    if not np.array_equal(completed[visible], matrix[visible]):
        raise ValueError("visible observations changed during completion")

    coordinates = np.argwhere(missing_mask)
    imputed_cells = []
    for row_position, column_position in coordinates:
        row_id = rows[row_position] if rows is not None else int(row_position)
        if isinstance(row_id, np.generic):
            row_id = row_id.item()
        column_name = columns[column_position] if columns is not None else str(column_position)
        if isinstance(column_name, np.generic):
            column_name = column_name.item()
        imputed_cells.append({
            "row_position": int(row_position),
            "row_id": row_id,
            "column_position": int(column_position),
            "column_name": column_name,
            "predicted_value": float(completed[row_position, column_position]),
        })

    report = {
        "status": "succeeded",
        "mode": "real_completion",
        "method": "TensorLy CP-ALS",
        "input_shape": [int(matrix.shape[0]), int(matrix.shape[1])],
        "feature_names": columns,
        "parameters": {
            "rank": int(rank),
            "random_state": int(random_state),
            "n_iter_max": int(n_iter_max),
        },
        "observed_cell_count": int(visible.sum()),
        "missing_cell_count": int(missing_mask.sum()),
        "missing_rate": float(missing_mask.mean()),
        "imputed_cell_count": int(len(imputed_cells)),
        "normalization": "per-column z-score fitted on observed values only",
        "metrics": {
            "mae": None,
            "rmse": None,
            "reason": "真实缺失位置没有 ground truth，不能计算补全误差。",
        },
        "validation": {
            "shape_preserved": bool(completed.shape == matrix.shape),
            "observed_values_preserved": bool(np.array_equal(completed[visible], matrix[visible])),
            "predictions_finite": bool(np.isfinite(completed[missing_mask]).all()),
        },
        "imputed_cells": imputed_cells,
        "warnings": ["补全值为模型预测，使用前应结合业务规则或人工复核。"],
    }
    return CompletionResult(completed_values=completed, imputed_mask=missing_mask, report=report)


def make_artificial_mask(observed_mask: np.ndarray, missing_rate: float, seed: int) -> np.ndarray:
    """Select known cells to hide for controlled evaluation."""
    observed_mask = np.asarray(observed_mask, dtype=bool)
    if observed_mask.ndim != 2:
        raise ValueError("observed_mask must be a two-dimensional matrix")
    if not 0 < missing_rate < 1:
        raise ValueError("missing_rate must be between 0 and 1")
    positions = np.argwhere(observed_mask)
    if len(positions) < 2:
        raise ValueError("at least two observed values are required")
    hidden_count = max(1, int(round(len(positions) * missing_rate)))
    if hidden_count >= len(positions):
        raise ValueError("mask would hide every observed value")
    selected = np.random.default_rng(seed).choice(len(positions), size=hidden_count, replace=False)
    artificial_mask = np.zeros_like(observed_mask, dtype=bool)
    artificial_mask[tuple(positions[selected].T)] = True
    return artificial_mask


def run_completion(
    values: np.ndarray,
    visible_mask: np.ndarray,
    rank: int = 5,
    n_iter_max: int = 250,
    random_state: int = 42,
) -> CompletionResult:
    """Controlled-completion primitive; keeps visible cells unchanged."""
    matrix = np.asarray(values, dtype=np.float64)
    visible = np.asarray(visible_mask, dtype=bool)
    if matrix.ndim != 2 or visible.shape != matrix.shape:
        raise ValueError("values and visible_mask must be same-shaped 2D arrays")
    if not np.isfinite(matrix[visible]).all():
        raise ValueError("visible values must all be finite")
    if not 1 <= rank <= min(matrix.shape):
        raise ValueError("rank must be between 1 and the smaller matrix dimension")
    factors = parafac(
        tl.tensor(np.where(visible, matrix, 0.0), dtype=tl.float64),
        rank=rank,
        mask=tl.tensor(visible, dtype=tl.float64),
        init="random",
        n_iter_max=n_iter_max,
        tol=1e-7,
        random_state=random_state,
        normalize_factors=False,
    )
    predicted = np.asarray(tl.to_numpy(tl.cp_to_tensor(factors)), dtype=np.float64)
    if predicted.shape != matrix.shape or not np.isfinite(predicted).all():
        raise ValueError("TensorLy returned invalid predictions")
    predicted[visible] = matrix[visible]
    return CompletionResult(
        completed_values=predicted,
        imputed_mask=~visible,
        report={
            "status": "succeeded",
            "mode": "controlled_completion",
            "method": "TensorLy CP-ALS",
            "input_shape": [int(matrix.shape[0]), int(matrix.shape[1])],
            "parameters": {"rank": rank, "random_state": random_state, "n_iter_max": n_iter_max},
            "validation": {
                "shape_preserved": bool(predicted.shape == matrix.shape),
                "observed_values_preserved": bool(np.array_equal(predicted[visible], matrix[visible])),
                "predictions_finite": bool(np.isfinite(predicted).all()),
            },
        },
    )


def calculate_metrics(truth: np.ndarray, prediction: np.ndarray, evaluation_mask: np.ndarray) -> dict[str, float | int]:
    """Calculate MAE/RMSE only at artificially hidden, known cells."""
    truth = np.asarray(truth, dtype=np.float64)
    prediction = np.asarray(prediction, dtype=np.float64)
    evaluation_mask = np.asarray(evaluation_mask, dtype=bool)
    if truth.shape != prediction.shape or truth.shape != evaluation_mask.shape:
        raise ValueError("truth, prediction, and evaluation_mask shapes differ")
    if not evaluation_mask.any():
        raise ValueError("evaluation_mask must include at least one cell")
    errors = prediction[evaluation_mask] - truth[evaluation_mask]
    return {
        "n_evaluated": int(evaluation_mask.sum()),
        "mae": float(np.mean(np.abs(errors))),
        "rmse": float(np.sqrt(np.mean(np.square(errors)))),
    }
