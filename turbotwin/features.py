"""Feature engineering shared by offline training and the live twin.

Both paths call window_features() on the same trailing window, so the twin
sees exactly the features the model was trained on.
"""
from __future__ import annotations

import numpy as np

from .physical import COLUMNS, INFORMATIVE

WINDOW = 30      # cycles of history per prediction
RUL_CAP = 125    # piecewise-linear target: engines look "healthy" above this (standard for C-MAPSS)
SENSOR_IDX = [COLUMNS.index(s) for s in INFORMATIVE]


class Scaler:
    def __init__(self, mean: np.ndarray | None = None, std: np.ndarray | None = None):
        self.mean, self.std = mean, std

    def fit(self, x: np.ndarray) -> "Scaler":
        self.mean = x.mean(axis=0)
        self.std = x.std(axis=0)
        self.std[self.std < 1e-9] = 1.0
        return self

    def transform(self, x: np.ndarray) -> np.ndarray:
        return (x - self.mean) / self.std


def window_features(win: np.ndarray) -> np.ndarray:
    """Mean and least-squares slope of each standardized sensor over the window."""
    n = win.shape[0]
    mean = win.mean(axis=0)
    if n < 3:
        slope = np.zeros_like(mean)
    else:
        x = np.arange(n) - (n - 1) / 2.0
        slope = (x[:, None] * (win - mean)).sum(axis=0) / (x ** 2).sum()
    return np.concatenate([mean, slope])


def engine_feature_matrix(z: np.ndarray) -> np.ndarray:
    """Causal features for every cycle of one engine (row t only uses cycles <= t)."""
    return np.array([window_features(z[max(0, t - WINDOW + 1): t + 1]) for t in range(len(z))])


def split_units(arr: np.ndarray):
    for unit in np.unique(arr[:, 0]):
        run = arr[arr[:, 0] == unit]
        yield int(unit), run[np.argsort(run[:, 1])]


def build_training_set(arr: np.ndarray, sensor_scaler: Scaler):
    """X, capped-RUL y, and unit id for every cycle of every run-to-failure engine."""
    xs, ys, units = [], [], []
    for unit, run in split_units(arr):
        z = sensor_scaler.transform(run[:, SENSOR_IDX])
        xs.append(engine_feature_matrix(z))
        rul = run[-1, 1] - run[:, 1]
        ys.append(np.minimum(rul, RUL_CAP))
        units.append(np.full(len(run), unit))
    return np.vstack(xs), np.concatenate(ys), np.concatenate(units)


def build_last_window_set(arr: np.ndarray, sensor_scaler: Scaler):
    """One feature row per engine at its last observed cycle (C-MAPSS test protocol)."""
    xs, units = [], []
    for unit, run in split_units(arr):
        z = sensor_scaler.transform(run[:, SENSOR_IDX])
        xs.append(window_features(z[-WINDOW:]))
        units.append(unit)
    return np.array(xs), np.array(units)
