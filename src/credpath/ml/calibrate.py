"""Probability calibration fitted on validation data and saved as plain JSON (never pickle)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

from credpath.common.errors import CredPathError

_PROB_EPS = 1e-6


class CalibrationError(CredPathError):
    """Raised when calibration fitting or deserialisation fails."""


@dataclass(frozen=True)
class IsotonicCalibrator:
    """Piecewise-linear monotonic probability calibrator."""

    x_thresholds: tuple[float, ...]
    y_thresholds: tuple[float, ...]
    kind: Literal["isotonic"] = "isotonic"

    def predict(self, raw_probs: NDArray[np.float64]) -> NDArray[np.float64]:
        """Map raw probabilities in [0, 1] to calibrated probabilities in [0, 1]."""
        arr = np.asarray(raw_probs, dtype=np.float64)
        calibrated = np.interp(arr, self.x_thresholds, self.y_thresholds)
        return np.clip(calibrated, 0.0, 1.0).astype(np.float64)

    def to_dict(self) -> dict[str, Any]:
        """Serialise parameters as plain JSON-ready types."""
        return {
            "kind": self.kind,
            "x_thresholds": list(self.x_thresholds),
            "y_thresholds": list(self.y_thresholds),
        }


@dataclass(frozen=True)
class PlattCalibrator:
    """Logistic (Platt) probability calibrator over log-odds of raw probabilities."""

    coef: float
    intercept: float
    kind: Literal["platt"] = "platt"

    def predict(self, raw_probs: NDArray[np.float64]) -> NDArray[np.float64]:
        """Map raw probabilities in [0, 1] to calibrated probabilities in [0, 1]."""
        clipped = np.clip(np.asarray(raw_probs, dtype=np.float64), _PROB_EPS, 1.0 - _PROB_EPS)
        logits = np.log(clipped / (1.0 - clipped))
        z = self.coef * logits + self.intercept
        calibrated = 1.0 / (1.0 + np.exp(-np.clip(z, -60.0, 60.0)))
        return np.clip(calibrated, 0.0, 1.0).astype(np.float64)

    def to_dict(self) -> dict[str, Any]:
        """Serialise parameters as plain JSON-ready types."""
        return {
            "kind": self.kind,
            "coef": self.coef,
            "intercept": self.intercept,
        }


Calibrator = IsotonicCalibrator | PlattCalibrator


def fit_calibrator(
    raw_probs: NDArray[np.float64],
    y_true: NDArray[np.int64],
    *,
    method: Literal["isotonic", "platt"] = "isotonic",
) -> Calibrator:
    """Fit an isotonic or Platt calibrator on validation raw probabilities and labels.

    Args:
        raw_probs: 1-D array of raw model probabilities in [0, 1].
        y_true: 1-D binary integer target array (0 or 1).
        method: ``"isotonic"`` or ``"platt"``.

    Returns:
        Fitted JSON-serialisable calibrator.

    Raises:
        CalibrationError: On mismatched lengths or missing binary classes.
    """
    probs = np.asarray(raw_probs, dtype=np.float64)
    targets = np.asarray(y_true, dtype=np.int64)
    if probs.ndim != 1 or targets.ndim != 1 or len(probs) != len(targets) or len(probs) == 0:
        raise CalibrationError("raw_probs and y_true must be non-empty 1-D arrays of equal length")
    if len(np.unique(targets)) < 2:
        raise CalibrationError("calibration requires both positive and negative labels")

    if method == "isotonic":
        iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")
        iso.fit(probs, targets)
        return IsotonicCalibrator(
            x_thresholds=tuple(float(v) for v in iso.X_thresholds_),
            y_thresholds=tuple(float(v) for v in iso.y_thresholds_),
        )

    if method == "platt":
        clipped = np.clip(probs, _PROB_EPS, 1.0 - _PROB_EPS)
        logits = np.log(clipped / (1.0 - clipped)).reshape(-1, 1)
        lr = LogisticRegression(C=1e6, solver="lbfgs", max_iter=1000)
        lr.fit(logits, targets)
        return PlattCalibrator(
            coef=float(lr.coef_[0, 0]),
            intercept=float(lr.intercept_[0]),
        )

    raise CalibrationError(f"unsupported calibration method: {method!r}")


def calibrator_from_dict(payload: dict[str, Any]) -> Calibrator:
    """Reconstruct a calibrator from plain JSON parameters."""
    kind = payload.get("kind")
    if kind == "isotonic":
        xs = payload.get("x_thresholds")
        ys = payload.get("y_thresholds")
        if not isinstance(xs, list) or not isinstance(ys, list) or len(xs) != len(ys) or not xs:
            raise CalibrationError("invalid isotonic calibration thresholds in calibration.json")
        return IsotonicCalibrator(
            x_thresholds=tuple(float(v) for v in xs),
            y_thresholds=tuple(float(v) for v in ys),
        )
    if kind == "platt":
        coef = payload.get("coef")
        intercept = payload.get("intercept")
        if not isinstance(coef, (int, float)) or not isinstance(intercept, (int, float)):
            raise CalibrationError("invalid platt calibration parameters in calibration.json")
        return PlattCalibrator(coef=float(coef), intercept=float(intercept))
    raise CalibrationError(f"unknown calibrator kind: {kind!r}")
