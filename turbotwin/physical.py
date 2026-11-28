"""Physical layer: a simulated turbofan engine fleet.

The degradation model follows the idea NASA used to generate the C-MAPSS
run-to-failure data (Saxena et al., 2008): each engine starts with some
manufacturing wear, and damage grows faster and faster with usage until the
health margin reaches zero. Every engine gets its own initial wear, nominal
life and curve shape, so no two engines age the same way.

Output rows use the exact C-MAPSS column layout
(unit, cycle, 3 operating settings, 21 sensors), so the rest of the pipeline
runs unchanged on the real NASA files.
"""
from __future__ import annotations

import numpy as np

COLUMNS = ["unit", "cycle", "op1", "op2", "op3"] + [f"s{i}" for i in range(1, 22)]

# sensor -> (healthy value, change at failure, measurement noise std)
# Healthy values and noise levels are in the range of C-MAPSS FD001.
SENSOR_SPEC = {
    "s1": (518.67, 0.0, 0.0),      # T2   fan inlet temperature
    "s2": (642.0, 1.6, 0.5),       # T24  LPC outlet temperature
    "s3": (1585.0, 16.0, 6.0),     # T30  HPC outlet temperature
    "s4": (1400.0, 30.0, 9.0),     # T50  LPT outlet temperature
    "s5": (14.62, 0.0, 0.0),       # P2   fan inlet pressure
    "s6": (21.61, 0.0, 0.001),     # P15  bypass-duct pressure
    "s7": (554.3, -3.0, 0.9),      # P30  HPC outlet pressure
    "s8": (2388.05, 0.18, 0.07),   # Nf   physical fan speed
    "s9": (9050.0, 45.0, 22.0),    # Nc   physical core speed
    "s10": (1.3, 0.0, 0.0),        # epr  engine pressure ratio
    "s11": (47.3, 1.2, 0.27),      # Ps30 HPC outlet static pressure
    "s12": (522.0, -2.8, 0.74),    # phi  fuel flow / Ps30
    "s13": (2388.05, 0.18, 0.07),  # NRf  corrected fan speed
    "s14": (8135.0, 35.0, 19.0),   # NRc  corrected core speed
    "s15": (8.41, 0.14, 0.037),    # BPR  bypass ratio
    "s16": (0.03, 0.0, 0.0),       # farB burner fuel-air ratio
    "s17": (391.5, 5.0, 1.5),      # htBleed bleed enthalpy
    "s18": (2388.0, 0.0, 0.0),     # Nf_dmd demanded fan speed
    "s19": (100.0, 0.0, 0.0),      # PCNfR_dmd
    "s20": (38.95, -0.9, 0.18),    # W31  HPT coolant bleed
    "s21": (23.37, -0.55, 0.11),   # W32  LPT coolant bleed
}
SENSORS = list(SENSOR_SPEC)
# The 14 sensors that carry degradation signal (the same 14 used in most FD001 studies).
INFORMATIVE = [name for name, (_, delta, _) in SENSOR_SPEC.items() if delta != 0.0]

_BASE = np.array([v[0] for v in SENSOR_SPEC.values()])
_DELTA = np.array([v[1] for v in SENSOR_SPEC.values()])
_NOISE = np.array([v[2] for v in SENSOR_SPEC.values()])


def wear_rate(load: float) -> float:
    """Wear per cycle relative to full load. Derating to 80% throttle cuts wear to 64%."""
    return float(load) ** 2


class EngineSimulator:
    """One physical engine. Call step() once per flight cycle."""

    def __init__(self, unit: int, rng: np.random.Generator,
                 life: float | None = None, shape: float | None = None, w0: float | None = None):
        self.unit = int(unit)
        self.rng = rng
        self.life = float(rng.uniform(130, 360) if life is None else life)
        self.shape = float(rng.uniform(1.6, 2.6) if shape is None else shape)
        self.w0 = float(rng.uniform(0.0, 0.08) if w0 is None else w0)
        self.offsets = rng.normal(0.0, 0.5, size=len(SENSORS)) * _NOISE  # unit-to-unit variation
        self.age = 0.0      # effective usage, in full-load cycles
        self.cycle = 0      # flight cycles flown
        self.load = 1.0     # throttle setting, 1.0 = full rated
        self.failed = False

    def damage(self) -> float:
        frac = min(self.age / self.life, 1.0)
        return self.w0 + (1.0 - self.w0) * frac ** self.shape

    def true_rul(self) -> float:
        """Ground truth the twin never sees: cycles left at the current load."""
        if self.failed:
            return 0.0
        return max(0.0, (self.life - self.age) / wear_rate(self.load))

    def set_load(self, load: float) -> None:
        self.load = float(np.clip(load, 0.5, 1.0))

    def step(self) -> np.ndarray | None:
        if self.failed:
            return None
        self.cycle += 1
        self.age += wear_rate(self.load)
        if self.age >= self.life:
            self.age = self.life
            self.failed = True
        d = self.damage()
        sensors = _BASE + self.offsets + _DELTA * d + self.rng.normal(0.0, 1.0, len(SENSORS)) * _NOISE
        ops = [self.rng.normal(0.0, 0.0022), self.rng.normal(0.0, 0.0003), 100.0 * self.load]
        return np.concatenate([[self.unit, self.cycle], ops, sensors])


def run_to_failure(n_units: int, seed: int) -> np.ndarray:
    """A C-MAPSS-style training set: every engine flown at full load until it fails."""
    rng = np.random.default_rng(seed)
    rows = []
    for unit in range(1, n_units + 1):
        eng = EngineSimulator(unit, rng)
        while (row := eng.step()) is not None:
            rows.append(row)
    return np.array(rows)


def truncate_for_test(full: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Cut each run at a random cycle, like the C-MAPSS test files. Returns (rows, true RUL per unit)."""
    rng = np.random.default_rng(seed)
    kept, rul = [], []
    for unit in np.unique(full[:, 0]):
        run = full[full[:, 0] == unit]
        length = len(run)
        cut = int(rng.integers(max(10, int(0.25 * length)), length))
        kept.append(run[:cut])
        rul.append(length - cut)
    return np.vstack(kept), np.array(rul, dtype=float)


def save_cmapss_txt(path, arr: np.ndarray) -> None:
    np.savetxt(path, arr, fmt=["%d", "%d"] + ["%.4f"] * (arr.shape[1] - 2))


def load_cmapss_txt(path) -> np.ndarray:
    """Loads our files or the real NASA C-MAPSS train_FD00x.txt / test_FD00x.txt files."""
    arr = np.loadtxt(path)
    if arr.ndim != 2 or arr.shape[1] != len(COLUMNS):
        raise ValueError(f"{path}: expected {len(COLUMNS)} columns in C-MAPSS layout, got {arr.shape}")
    return arr
