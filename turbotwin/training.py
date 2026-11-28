"""Offline training: fit scalers, a ridge baseline and a bagged MLP ensemble, then calibrate the band."""
from __future__ import annotations

import numpy as np

from .features import SENSOR_IDX, Scaler, build_training_set, split_units
from .models import MLP, SIGMA_EDGES, Ridge, TwinModel, rmse


def train(train_arr: np.ndarray, seed: int = 0, n_models: int = 5, val_frac: float = 0.2,
          hidden=(64, 32), log=print) -> tuple[TwinModel, dict]:
    rng = np.random.default_rng(seed)
    sensor_scaler = Scaler().fit(train_arr[:, SENSOR_IDX])
    x_raw, y, units = build_training_set(train_arr, sensor_scaler)
    feature_scaler = Scaler().fit(x_raw)
    x = feature_scaler.transform(x_raw)

    all_units = np.unique(units)
    val_units = rng.choice(all_units, size=max(1, int(val_frac * len(all_units))), replace=False)
    va = np.isin(units, val_units)
    tr_units = np.setdiff1d(all_units, val_units)
    rows_of = {u: np.flatnonzero(units == u) for u in tr_units}
    log(f"rows: {len(x)}  engines: {len(tr_units)} train / {len(val_units)} validation  features: {x.shape[1]}")

    ridge = Ridge(alpha=1.0).fit(x[~va], y[~va])
    ridge_val = rmse(ridge.predict(x[va]), y[va])
    log(f"ridge baseline     validation RMSE {ridge_val:6.2f}")

    mlps = []
    for k in range(n_models):
        boot = rng.choice(tr_units, size=len(tr_units), replace=True)  # bag whole engines
        idx = np.concatenate([rows_of[u] for u in boot])
        mlp = MLP([x.shape[1], *hidden, 1], seed=seed * 100 + k)
        best = mlp.fit(x[idx], y[idx], x[va], y[va], seed=seed * 100 + k)
        mlps.append(mlp)
        log(f"mlp {k + 1}/{n_models}          validation RMSE {best:6.2f}")

    preds = np.stack([m.predict(x[va]) for m in mlps])
    mean = preds.mean(axis=0)
    ens_val = rmse(mean, y[va])
    log(f"ensemble (mean)    validation RMSE {ens_val:6.2f}")

    # Residual std per predicted-RUL bin -> calibrated uncertainty band.
    resid = mean - y[va]
    bins = np.digitize(mean, SIGMA_EDGES)
    sigma = np.array([np.sqrt(np.mean(resid[bins == b] ** 2)) if np.sum(bins == b) >= 20 else ens_val
                      for b in range(len(SIGMA_EDGES) + 1)])

    # Healthy sensor noise per engine (first 30 cycles), for the drift score.
    healthy_std = np.mean([run[:30, SENSOR_IDX].std(axis=0) for _, run in split_units(train_arr)], axis=0)
    healthy_std[healthy_std < 1e-9] = 1.0

    lives = np.array([run[-1, 1] for _, run in split_units(train_arr)])
    meta = {"train_engines": int(len(all_units)), "train_rows": int(len(x)),
            "life_p05": float(np.percentile(lives, 5)), "life_median": float(np.median(lives))}
    model = TwinModel(sensor_scaler, feature_scaler, ridge, mlps, sigma, healthy_std, meta)
    metrics = {"validation_rmse_ridge": round(ridge_val, 2), "validation_rmse_ensemble": round(ens_val, 2),
               "sigma_by_predicted_rul_bin": [round(float(s), 2) for s in sigma], **meta}
    return model, metrics
