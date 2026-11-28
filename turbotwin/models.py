"""RUL models in plain numpy: a ridge baseline and a bagged MLP ensemble.

The ensemble gives a mean prediction plus an uncertainty band:
  total std = sqrt(ensemble spread^2 + calibrated residual std^2)
where the residual std is measured on held-out engines, per predicted-RUL bin.
"""
from __future__ import annotations

import json

import numpy as np

from .features import RUL_CAP, Scaler


class Ridge:
    def __init__(self, alpha: float = 1.0, w: np.ndarray | None = None):
        self.alpha, self.w = alpha, w

    def fit(self, x: np.ndarray, y: np.ndarray) -> "Ridge":
        xb = np.hstack([x, np.ones((len(x), 1))])
        reg = self.alpha * np.eye(xb.shape[1])
        reg[-1, -1] = 0.0  # do not shrink the bias
        self.w = np.linalg.solve(xb.T @ xb + reg, xb.T @ y)
        return self

    def predict(self, x: np.ndarray) -> np.ndarray:
        return np.clip(np.hstack([x, np.ones((len(x), 1))]) @ self.w, 0.0, RUL_CAP)


class MLP:
    """Fully connected ReLU network trained with Adam on MSE, with early stopping."""

    def __init__(self, sizes: list[int], seed: int = 0):
        rng = np.random.default_rng(seed)
        self.W = [rng.normal(0, np.sqrt(2.0 / a), size=(a, b)) for a, b in zip(sizes[:-1], sizes[1:])]
        self.b = [np.zeros(b) for b in sizes[1:]]

    def _forward(self, x):
        hs, zs = [x], []
        for i, (w, b) in enumerate(zip(self.W, self.b)):
            z = hs[-1] @ w + b
            zs.append(z)
            hs.append(z if i == len(self.W) - 1 else np.maximum(z, 0.0))
        return hs, zs

    def predict(self, x: np.ndarray) -> np.ndarray:
        return np.clip(self._forward(x)[0][-1][:, 0] * RUL_CAP, 0.0, RUL_CAP)

    def fit(self, x, y, xv, yv, epochs=120, batch=256, lr=1e-3, patience=12, seed=0, l2=1e-5):
        rng = np.random.default_rng(seed)
        t = (y / RUL_CAP)[:, None]
        params = self.W + self.b
        m = [np.zeros_like(p) for p in params]
        v = [np.zeros_like(p) for p in params]
        step, best, best_params, bad = 0, np.inf, None, 0
        for _ in range(epochs):
            order = rng.permutation(len(x))
            for start in range(0, len(x), batch):
                idx = order[start:start + batch]
                hs, zs = self._forward(x[idx])
                d = 2.0 * (hs[-1] - t[idx]) / len(idx)
                grads_w, grads_b = [None] * len(self.W), [None] * len(self.b)
                for i in reversed(range(len(self.W))):
                    grads_w[i] = hs[i].T @ d + l2 * self.W[i]
                    grads_b[i] = d.sum(axis=0)
                    if i > 0:
                        d = (d @ self.W[i].T) * (zs[i - 1] > 0)
                step += 1
                for j, g in enumerate(grads_w + grads_b):
                    m[j] = 0.9 * m[j] + 0.1 * g
                    v[j] = 0.999 * v[j] + 0.001 * g * g
                    mh, vh = m[j] / (1 - 0.9 ** step), v[j] / (1 - 0.999 ** step)
                    params[j] -= lr * mh / (np.sqrt(vh) + 1e-8)
            val = rmse(self.predict(xv), yv)
            if val < best - 1e-3:
                best, bad = val, 0
                best_params = [p.copy() for p in params]
            else:
                bad += 1
                if bad >= patience:
                    break
        for j, p in enumerate(best_params):
            params[j][...] = p
        return best


def rmse(pred, true) -> float:
    return float(np.sqrt(np.mean((np.asarray(pred) - np.asarray(true)) ** 2)))


def nasa_score(pred, true) -> float:
    """PHM08 asymmetric score: late predictions (pred > true) cost more than early ones."""
    d = np.asarray(pred) - np.asarray(true)
    return float(np.sum(np.where(d < 0, np.exp(-d / 13.0) - 1, np.exp(d / 10.0) - 1)))


SIGMA_EDGES = np.array([25.0, 50.0, 75.0, 100.0])  # predicted-RUL bins for the residual std
SIGMA_CENTERS = np.array([12.5, 37.5, 62.5, 87.5, 112.5])  # interpolate between bins for a smooth band


class TwinModel:
    """Everything the live twin needs: scalers, models and the uncertainty calibration."""

    def __init__(self, sensor_scaler: Scaler, feature_scaler: Scaler, ridge: Ridge,
                 mlps: list[MLP], sigma: np.ndarray, healthy_std: np.ndarray, meta: dict | None = None):
        self.sensor_scaler = sensor_scaler
        self.feature_scaler = feature_scaler
        self.ridge = ridge
        self.mlps = mlps
        self.sigma = sigma
        self.healthy_std = healthy_std
        self.meta = meta or {}

    def predict(self, raw_features: np.ndarray):
        """Returns (mean RUL, total std, ridge RUL), each shape (n,)."""
        f = self.feature_scaler.transform(raw_features)
        preds = np.stack([m.predict(f) for m in self.mlps])
        mean = preds.mean(axis=0)
        spread = preds.std(axis=0)
        resid = np.interp(mean, SIGMA_CENTERS, self.sigma)
        return mean, np.sqrt(spread ** 2 + resid ** 2), self.ridge.predict(f)

    def save(self, path) -> None:
        arrays = {
            "sensor_mean": self.sensor_scaler.mean, "sensor_std": self.sensor_scaler.std,
            "feat_mean": self.feature_scaler.mean, "feat_std": self.feature_scaler.std,
            "ridge_w": self.ridge.w, "sigma": self.sigma, "healthy_std": self.healthy_std,
            "meta": np.array(json.dumps({**self.meta, "n_mlps": len(self.mlps),
                                         "n_layers": len(self.mlps[0].W)})),
        }
        for k, mlp in enumerate(self.mlps):
            for i, (w, b) in enumerate(zip(mlp.W, mlp.b)):
                arrays[f"m{k}_W{i}"] = w
                arrays[f"m{k}_b{i}"] = b
        np.savez_compressed(path, **arrays)

    @classmethod
    def load(cls, path) -> "TwinModel":
        z = np.load(path)
        meta = json.loads(str(z["meta"]))
        mlps = []
        for k in range(meta["n_mlps"]):
            mlp = MLP.__new__(MLP)
            mlp.W = [z[f"m{k}_W{i}"] for i in range(meta["n_layers"])]
            mlp.b = [z[f"m{k}_b{i}"] for i in range(meta["n_layers"])]
            mlps.append(mlp)
        return cls(Scaler(z["sensor_mean"], z["sensor_std"]), Scaler(z["feat_mean"], z["feat_std"]),
                   Ridge(w=z["ridge_w"]), mlps, z["sigma"], z["healthy_std"], meta)
