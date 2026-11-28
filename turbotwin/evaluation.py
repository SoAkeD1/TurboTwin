"""Offline evaluation on engines the model never saw.

1. RUL accuracy, C-MAPSS protocol: one prediction per engine at its last observed cycle.
2. Band calibration: how often the true (capped) RUL falls inside the 90% band.
3. Maintenance policy replay: twin-triggered maintenance vs. a fixed-interval rule vs. run-to-failure.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .features import RUL_CAP, SENSOR_IDX, WINDOW, build_last_window_set, engine_feature_matrix, split_units
from .models import TwinModel, nasa_score, rmse
from .twin import Z90


def accuracy(model: TwinModel, test_rows: np.ndarray, test_rul: np.ndarray) -> dict:
    x, _ = build_last_window_set(test_rows, model.sensor_scaler)
    mean, std, ridge = model.predict(x)
    true = np.minimum(test_rul, RUL_CAP)
    inside = (true >= mean - Z90 * std) & (true <= mean + Z90 * std)
    return {
        "test_engines": int(len(true)),
        "rmse_ensemble": round(rmse(mean, true), 2),
        "rmse_ridge": round(rmse(ridge, true), 2),
        "nasa_score_ensemble": round(nasa_score(mean, true), 1),
        "nasa_score_ridge": round(nasa_score(ridge, true), 1),
        "band90_coverage": round(float(inside.mean()), 3),
        "_pred": mean, "_std": std, "_true": true,
    }


def engine_trajectory(model: TwinModel, run: np.ndarray):
    z = model.sensor_scaler.transform(run[:, SENSOR_IDX])
    mean, std, _ = model.predict(engine_feature_matrix(z))
    return mean, std


def _twin_outcome(lows: list[np.ndarray], threshold: float) -> dict:
    fail, waste = 0, []
    for low in lows:
        life = len(low)
        hits = np.flatnonzero((low <= threshold) & (np.arange(life) >= WINDOW - 1))
        if len(hits) == 0 or hits[0] >= life - 1:  # never triggered before the failure cycle
            fail += 1
        else:
            waste.append(life - (hits[0] + 1))
    return {"unplanned_failures": fail, "mean_unused_life": round(float(np.mean(waste)), 1) if waste else 0.0}


def policy_replay(model: TwinModel, fleet: np.ndarray, fixed_interval: float, threshold: float = 20.0,
                  sweep=(5, 10, 15, 20, 30, 40)) -> dict:
    """Replay each run-to-failure engine cycle by cycle and see when each policy would pull it.

    The twin pulls an engine the first cycle its pessimistic RUL (low end of the 90% band)
    drops to `threshold`. The threshold is fixed in advance; `sweep` is reported only as a
    sensitivity analysis, not used to pick the headline number.
    """
    lows, fixed_fail, fixed_waste = [], 0, []
    for _, run in split_units(fleet):
        mean, std = engine_trajectory(model, run)
        lows.append(np.maximum(0.0, mean - Z90 * std))
        if len(run) <= fixed_interval:
            fixed_fail += 1
        else:
            fixed_waste.append(len(run) - fixed_interval)
    n = len(lows)
    return {
        "engines": n,
        "trigger_threshold_cycles": threshold,
        "fixed_interval_cycles": round(float(fixed_interval), 1),
        "run_to_failure": {"unplanned_failures": n, "mean_unused_life": 0.0},
        "fixed_interval": {"unplanned_failures": fixed_fail,
                           "mean_unused_life": round(float(np.mean(fixed_waste)), 1) if fixed_waste else 0.0},
        "digital_twin": _twin_outcome(lows, threshold),
        "threshold_sweep": {str(t): _twin_outcome(lows, t) for t in sweep},
    }


def make_plots(model: TwinModel, acc: dict, fleet: np.ndarray, policy: dict, out_dir: Path) -> list[str]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    made = []

    runs = list(split_units(fleet))
    lengths = np.array([len(r) for _, r in runs])
    unit, run = runs[int(np.argsort(lengths)[len(lengths) // 2])]
    mean, std = engine_trajectory(model, run)
    cyc = run[:, 1]
    true = run[-1, 1] - cyc
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.fill_between(cyc, np.maximum(0, mean - Z90 * std), mean + Z90 * std, alpha=0.2, color="#2b6cb0",
                    label="90% band")
    ax.plot(cyc, mean, color="#2b6cb0", lw=2, label="Twin estimate")
    ax.plot(cyc, np.minimum(true, RUL_CAP), "k--", lw=1.2, label=f"True RUL (capped at {RUL_CAP})")
    ax.set_xlabel("Flight cycle")
    ax.set_ylabel("Remaining useful life (cycles)")
    ax.set_title(f"Unseen engine {unit}: twin RUL estimate over its whole life")
    ax.legend(frameon=False)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_dir / "rul_trajectory.png", dpi=140)
    plt.close(fig)
    made.append("rul_trajectory.png")

    fig, ax = plt.subplots(figsize=(5, 5))
    ax.errorbar(acc["_true"], acc["_pred"], yerr=Z90 * acc["_std"], fmt="o", ms=4, alpha=0.6,
                color="#2b6cb0", ecolor="#90cdf4", elinewidth=1)
    ax.plot([0, RUL_CAP], [0, RUL_CAP], "k--", lw=1)
    ax.set_xlabel("True RUL (cycles, capped)")
    ax.set_ylabel("Predicted RUL (cycles)")
    ax.set_title(f"Test engines: RMSE {acc['rmse_ensemble']}")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_dir / "pred_vs_true.png", dpi=140)
    plt.close(fig)
    made.append("pred_vs_true.png")

    names = ["Run to failure", f"Fixed interval\n({policy['fixed_interval_cycles']:.0f} cycles)", "Digital twin"]
    keys = ["run_to_failure", "fixed_interval", "digital_twin"]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.8))
    axes[0].bar(names, [policy[k]["unplanned_failures"] for k in keys], color=["#a0aec0", "#a0aec0", "#2b6cb0"])
    axes[0].set_title(f"Unplanned failures (of {policy['engines']} engines)")
    axes[1].bar(names, [policy[k]["mean_unused_life"] for k in keys], color=["#a0aec0", "#a0aec0", "#2b6cb0"])
    axes[1].set_title("Mean useful life thrown away (cycles)")
    for ax in axes:
        ax.grid(axis="y", alpha=0.3)
        ax.tick_params(axis="x", labelsize=8)
    fig.tight_layout()
    fig.savefig(out_dir / "policy_comparison.png", dpi=140)
    plt.close(fig)
    made.append("policy_comparison.png")
    return made
