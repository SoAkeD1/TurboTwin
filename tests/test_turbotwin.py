import tempfile
import unittest
from pathlib import Path

import numpy as np

from turbotwin.bus import MessageBus, topic_matches
from turbotwin.controller import MaintenancePolicy
from turbotwin.features import WINDOW, window_features
from turbotwin.models import MLP, Ridge, TwinModel, nasa_score, rmse
from turbotwin.physical import COLUMNS, EngineSimulator, load_cmapss_txt, run_to_failure, save_cmapss_txt
from turbotwin.service import TwinService
from turbotwin.training import train


class PhysicalLayer(unittest.TestCase):
    def test_engine_fails_and_damage_grows(self):
        eng = EngineSimulator(1, np.random.default_rng(0), life=150, shape=2.0, w0=0.02)
        damages = []
        while eng.step() is not None:
            damages.append(eng.damage())
        self.assertTrue(eng.failed)
        self.assertEqual(eng.cycle, 150)
        self.assertTrue(np.all(np.diff(damages) >= 0))
        self.assertAlmostEqual(damages[-1], 1.0)

    def test_derating_extends_life(self):
        a = EngineSimulator(1, np.random.default_rng(0), life=150, shape=2.0, w0=0.0)
        b = EngineSimulator(1, np.random.default_rng(0), life=150, shape=2.0, w0=0.0)
        b.set_load(0.8)
        while a.step() is not None:
            pass
        while b.step() is not None:
            pass
        self.assertGreater(b.cycle, a.cycle * 1.5)

    def test_cmapss_roundtrip(self):
        arr = run_to_failure(3, seed=1)
        self.assertEqual(arr.shape[1], len(COLUMNS))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "train.txt"
            save_cmapss_txt(p, arr)
            back = load_cmapss_txt(p)
        np.testing.assert_allclose(back, arr, atol=1e-3)


class Features(unittest.TestCase):
    def test_slope_of_a_line(self):
        t = np.arange(WINDOW, dtype=float)
        win = np.stack([2.0 * t + 1.0, -0.5 * t], axis=1)
        f = window_features(win)
        np.testing.assert_allclose(f[2:], [2.0, -0.5], atol=1e-9)
        np.testing.assert_allclose(f[:2], win.mean(axis=0))


class Models(unittest.TestCase):
    def test_ridge_recovers_linear_target(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=(400, 3))
        y = 60 + x @ np.array([10.0, -5.0, 2.0])
        self.assertLess(rmse(Ridge(alpha=1e-6).fit(x, y).predict(x), y), 1e-3)

    def test_mlp_learns_nonlinear_target(self):
        rng = np.random.default_rng(1)
        x = rng.uniform(-1, 1, size=(2000, 2))
        y = 60 + 40 * np.sin(2 * x[:, 0]) * x[:, 1]
        mlp = MLP([2, 32, 1], seed=0)
        base = rmse(np.full_like(y, y.mean()), y)
        best = mlp.fit(x[:1600], y[:1600], x[1600:], y[1600:], epochs=60)
        self.assertLess(best, base * 0.5)

    def test_nasa_score_penalises_late_more(self):
        self.assertGreater(nasa_score([60], [50]), nasa_score([40], [50]))


class TwinAndControl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, _ = train(run_to_failure(30, seed=3), n_models=2, log=lambda *_: None)

    def test_model_save_load_identical(self):
        x = np.random.default_rng(0).normal(size=(5, 28))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "m.npz"
            self.model.save(p)
            loaded = TwinModel.load(p)
        for a, b in zip(self.model.predict(x), loaded.predict(x)):
            np.testing.assert_allclose(a, b)

    def test_policy_levels(self):
        pol = MaintenancePolicy()
        base = {"warm": True, "load": 1.0}
        self.assertEqual(pol.evaluate({**base, "rul_low": 100})[0], "HEALTHY")
        self.assertEqual(pol.evaluate({**base, "rul_low": 40})[0], "PLAN_MAINTENANCE")
        status, cmds = pol.evaluate({**base, "rul_low": 15})
        self.assertEqual(status, "CRITICAL")
        self.assertEqual(cmds[0]["action"], "derate")
        self.assertEqual(pol.evaluate({**base, "rul_low": 15, "load": 0.8})[1], [])
        self.assertEqual(pol.evaluate({**base, "rul_low": 5})[1][0]["action"], "maintain")
        pol.auto_maintain = False
        self.assertEqual(pol.evaluate({**base, "rul_low": 5})[1][0]["action"], "derate")
        self.assertEqual(pol.evaluate({"failed": True})[0], "FAILED")

    def test_closed_loop_derates_and_maintains(self):
        svc = TwinService(self.model, n_engines=3, seed=5)
        for _ in range(400):
            svc.tick()
        snap = svc.snapshot()
        self.assertEqual(len(snap["engines"]), 3)
        self.assertGreater(snap["stats"]["auto_derates"], 0)  # the twin talked back to the engines
        self.assertGreater(snap["stats"]["auto_maintenance"], 0)
        before = snap["stats"]["maintenance"]
        svc.command(1, "maintain")
        self.assertEqual(svc.engines[1].cycle, 0)
        self.assertEqual(svc.snapshot()["stats"]["maintenance"], before + 1)


class Bus(unittest.TestCase):
    def test_wildcards(self):
        self.assertTrue(topic_matches("fleet/+/telemetry", "fleet/3/telemetry"))
        self.assertFalse(topic_matches("fleet/+/telemetry", "fleet/3/command"))
        self.assertTrue(topic_matches("fleet/#", "fleet/3/command"))
        got = []
        bus = MessageBus()
        bus.subscribe("fleet/+/command", lambda t, p: got.append((t, p)))
        bus.publish("fleet/2/command", {"action": "derate"})
        bus.publish("fleet/2/telemetry", {})
        self.assertEqual(got, [("fleet/2/command", {"action": "derate"})])


if __name__ == "__main__":
    unittest.main()
