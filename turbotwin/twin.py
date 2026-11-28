"""Digital twin layer: one EngineTwin mirrors one physical engine.

It ingests telemetry as it arrives, keeps the engine's recent history,
estimates remaining useful life with an uncertainty band, tracks sensor drift
against the engine's own healthy baseline, and exposes a state snapshot.
"""
from __future__ import annotations

from collections import deque
from statistics import NormalDist

import numpy as np

from .features import RUL_CAP, SENSOR_IDX, WINDOW, window_features
from .models import TwinModel
from .physical import COLUMNS, wear_rate

BAND_LEVEL = 0.90  # two-sided confidence of the RUL band
Z90 = NormalDist().inv_cdf(0.5 + BAND_LEVEL / 2)  # = 1.645 for a 90% band
BASELINE_CYCLES = 15
TRACKED = {"s4": COLUMNS.index("s4"), "s11": COLUMNS.index("s11")}  # T50 and Ps30 for the dashboard


class EngineTwin:
    def __init__(self, unit: int, model: TwinModel, history: int = 400, what_if_load: float = 0.8):
        self.unit = unit
        self.model = model
        self.what_if_load = what_if_load  # throttle used for the what-if RUL (the policy's derate load)
        self.z_window: deque = deque(maxlen=WINDOW)
        self.raw_window: deque = deque(maxlen=WINDOW)
        self.baseline: list = []
        self.history = {k: deque(maxlen=history) for k in
                        ("cycle", "rul", "low", "high", "health", "drift", "true", *TRACKED)}
        self.state: dict = {"unit": unit, "cycle": 0, "status": "WARMING_UP"}

    def ingest(self, row: np.ndarray, true_rul: float | None = None) -> dict:
        raw = row[SENSOR_IDX]
        self.raw_window.append(raw)
        self.z_window.append(self.model.sensor_scaler.transform(raw))
        if len(self.baseline) < BASELINE_CYCLES:
            self.baseline.append(raw)

        mean, std, ridge = self.model.predict(window_features(np.array(self.z_window))[None, :])
        mean, std, ridge = float(mean[0]), float(std[0]), float(ridge[0])
        load = float(row[COLUMNS.index("op3")]) / 100.0
        wr = wear_rate(load)
        base = np.mean(self.baseline, axis=0)
        drift = float(np.mean(np.abs(np.mean(self.raw_window, axis=0) - base) / self.model.healthy_std))

        st = {
            "unit": self.unit,
            "cycle": int(row[1]),
            "load": round(load, 3),
            "rul_nominal": mean,                      # cycles left at full load
            "rul": mean / wr,                         # cycles left at the current load
            "rul_low": max(0.0, mean - Z90 * std) / wr,
            "rul_high": (mean + Z90 * std) / wr,
            "rul_capped": mean >= RUL_CAP - 5,        # model cannot see further than RUL_CAP
            "rul_ridge": ridge / wr,
            "rul_if_derated": mean / wear_rate(self.what_if_load),  # what-if: same health, derated throttle
            "what_if_load": self.what_if_load,
            "health": float(np.clip(mean / RUL_CAP, 0.0, 1.0)),
            "drift": drift,
            "warm": len(self.z_window) >= WINDOW,
        }
        h = self.history
        h["cycle"].append(st["cycle"])
        h["rul"].append(round(st["rul"], 2))
        h["low"].append(round(st["rul_low"], 2))
        h["high"].append(round(st["rul_high"], 2))
        h["health"].append(round(st["health"], 4))
        h["drift"].append(round(drift, 3))
        h["true"].append(None if true_rul is None else round(float(true_rul), 2))
        for name, idx in TRACKED.items():
            h[name].append(round(float(row[idx]), 3))
        self.state.update(st)
        return self.state

    def snapshot(self, with_history: bool = True) -> dict:
        out = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in self.state.items()}
        if with_history:
            out["history"] = {k: list(v) for k, v in self.history.items()}
        return out
