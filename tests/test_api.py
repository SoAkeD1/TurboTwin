"""HTTP-level tests: every dashboard button and switch goes through these endpoints."""
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import numpy as np

from turbotwin.controller import MaintenancePolicy
from turbotwin.features import SENSOR_IDX, WINDOW, engine_feature_matrix, window_features
from turbotwin.physical import EngineSimulator, run_to_failure
from turbotwin.server import make_handler
from turbotwin.service import SPEED_MAX, SPEED_MIN, TwinService
from turbotwin.training import train
from turbotwin.twin import EngineTwin


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, _ = train(run_to_failure(30, seed=3), n_models=2, log=lambda *_: None)

    def setUp(self):
        # no background thread: the test drives time with tick(), so results are deterministic
        self.svc = TwinService(self.model, n_engines=4, seed=11)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.svc))
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    # ---------- helpers ----------
    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def post(self, path, body, raw=False):
        data = body if raw else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def state(self):
        return json.loads(self.get("/api/state")[1])

    def engine(self, unit):
        return next(e for e in self.state()["engines"] if e["unit"] == unit)

    # ---------- read endpoints ----------
    def test_state_exposes_real_config(self):
        cfg = self.state()["config"]
        pol = self.svc.policy
        self.assertEqual(cfg["plan_threshold"], pol.plan_threshold)
        self.assertEqual(cfg["critical_threshold"], pol.critical_threshold)
        self.assertEqual(cfg["maintain_threshold"], pol.maintain_threshold)
        self.assertEqual(cfg["derate_load"], pol.derate_load)
        self.assertEqual(cfg["window"], WINDOW)
        self.assertEqual(cfg["n_sensors_used"], len(SENSOR_IDX))
        self.assertEqual((cfg["speed_min"], cfg["speed_max"]), (SPEED_MIN, SPEED_MAX))
        # the UI reads these, so a backend change must show up in the API
        pol.plan_threshold, pol.derate_load = 70.0, 0.75
        cfg = self.state()["config"]
        self.assertEqual((cfg["plan_threshold"], cfg["derate_load"]), (70.0, 0.75))

    def test_static_files_and_traversal(self):
        self.assertEqual(self.get("/")[0], 200)
        self.assertEqual(self.get("/app.js")[0], 200)
        self.assertEqual(self.get("/api/report")[0], 200)
        self.assertEqual(self.get("/nope.html")[0], 404)
        self.assertEqual(self.get("/../README.md")[0], 404)
        self.assertEqual(self.get("/%2e%2e/README.md")[0], 404)

    # ---------- buttons ----------
    def test_maintain_button(self):
        for _ in range(5):
            self.svc.tick()
        before = self.state()["stats"]["maintenance"]
        code, body = self.post("/api/command", {"unit": 2, "action": "maintain"})
        self.assertEqual(code, 200)
        self.assertIn("state", body)  # instant feedback for the UI
        e = next(x for x in body["state"]["engines"] if x["unit"] == 2)
        self.assertEqual(e["cycle"], 0)
        self.assertEqual(body["state"]["stats"]["maintenance"], before + 1)

    def test_derate_then_restore_sticks(self):
        self.svc.policy.auto_maintain = False
        code, body = self.post("/api/command", {"unit": 1, "action": "derate"})
        self.assertEqual(code, 200)
        self.assertEqual(next(x for x in body["state"]["engines"] if x["unit"] == 1)["load"], self.svc.policy.derate_load)
        code, body = self.post("/api/command", {"unit": 1, "action": "normal"})
        self.assertEqual(code, 200)
        self.assertEqual(self.engine(1)["load"], 1.0)
        self.assertTrue(self.engine(1)["operator_hold"])
        # even if the engine goes critical, the auto-policy must not undo the operator's choice
        self.svc.engines[1].age = self.svc.engines[1].life * 0.97
        for _ in range(40):
            self.svc.tick()
            if self.svc.engines[1].failed:
                break
        self.assertEqual(self.svc.engines[1].load, 1.0)

    def test_auto_derate_still_works_without_operator(self):
        self.svc.policy.auto_maintain = False
        eng = self.svc.engines[3]
        eng.age = eng.life * 0.97
        for _ in range(40):
            self.svc.tick()
            if eng.load < 1.0 or eng.failed:
                break
        self.assertTrue(eng.load < 1.0 or eng.failed)
        self.assertGreater(self.svc.stats["auto_derates"] + self.svc.stats["failures"], 0)

    def test_derate_failed_engine_rejected(self):
        self.svc.policy.auto_maintain = False
        eng = self.svc.engines[4]
        eng.age = eng.life - 0.5
        self.svc.tick()
        self.assertTrue(eng.failed)
        code, body = self.post("/api/command", {"unit": 4, "action": "derate"})
        self.assertEqual(code, 400)
        code, _ = self.post("/api/command", {"unit": 4, "action": "maintain"})  # spare goes in at once
        self.assertEqual(code, 200)
        self.assertFalse(self.svc.engines[4].failed)

    def test_bad_commands_return_400_and_server_survives(self):
        cases = [{"unit": 99, "action": "maintain"}, {"unit": 1, "action": "explode"}, {"action": "maintain"},
                 {"unit": None, "action": "maintain"}, {"unit": "abc", "action": "derate"}, [1, 2]]
        for body in cases:
            code, resp = self.post("/api/command", body)
            self.assertEqual(code, 400, body)
            self.assertIn("error", resp)
        code, _ = self.post("/api/command", b"{not json", raw=True)
        self.assertEqual(code, 400)
        self.assertEqual(self.get("/api/state")[0], 200)

    # ---------- switches and slider ----------
    def test_switches_and_speed(self):
        code, body = self.post("/api/config", {"auto_derate": False, "auto_maintain": False, "speed": 6})
        self.assertEqual(code, 200)
        cfg = body["state"]["config"]
        self.assertEqual((cfg["auto_derate"], cfg["auto_maintain"], cfg["speed"]), (False, False, 6.0))
        self.assertEqual(self.post("/api/config", {"speed": 999})[1]["state"]["config"]["speed"], SPEED_MAX)
        self.assertEqual(self.post("/api/config", {"speed": 0})[1]["state"]["config"]["speed"], SPEED_MIN)
        for bad in ({"auto_derate": "yes"}, {"speed": "fast"}, {"speed": float("nan")}):
            self.assertEqual(self.post("/api/config", bad)[0], 400, bad)
        self.assertFalse(self.svc.policy.auto_derate)  # rejected requests change nothing

    def test_speed_changes_tick_rate(self):
        import time
        self.svc.configure({"speed": 2})
        self.svc.start()
        try:
            c0 = self.svc.stats["cycles"]; time.sleep(1.5); slow = self.svc.stats["cycles"] - c0
            self.svc.configure({"speed": 10})
            c0 = self.svc.stats["cycles"]; time.sleep(1.5); fast = self.svc.stats["cycles"] - c0
        finally:
            self.svc.stop()
        self.assertGreater(fast, slow * 2)


class CorrectnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, _ = train(run_to_failure(30, seed=3), n_models=2, log=lambda *_: None)

    def test_live_twin_matches_offline_features(self):
        eng = EngineSimulator(1, np.random.default_rng(5))
        rows = []
        while (r := eng.step()) is not None:
            rows.append(r)
        run = np.array(rows)
        offline = engine_feature_matrix(self.model.sensor_scaler.transform(run[:, SENSOR_IDX]))
        twin = EngineTwin(1, self.model)
        for t, row in enumerate(run):
            twin.ingest(row)
            live = window_features(np.array(twin.z_window))
            np.testing.assert_allclose(live, offline[t], atol=1e-12)

    def test_policy_boundaries_exact(self):
        pol = MaintenancePolicy()
        base = {"warm": True, "load": 1.0}
        self.assertEqual(pol.evaluate({**base, "rul_low": 60.0001})[0], "HEALTHY")
        self.assertEqual(pol.evaluate({**base, "rul_low": 60})[0], "PLAN_MAINTENANCE")
        self.assertEqual(pol.evaluate({**base, "rul_low": 25.0001})[0], "PLAN_MAINTENANCE")
        self.assertEqual(pol.evaluate({**base, "rul_low": 25})[0], "CRITICAL")
        self.assertEqual(pol.evaluate({**base, "rul_low": 10.0001})[1][0]["action"], "derate")
        self.assertEqual(pol.evaluate({**base, "rul_low": 10})[1][0]["action"], "maintain")

    def test_memory_bounded_over_long_run(self):
        svc = TwinService(self.model, n_engines=3, seed=1)
        for _ in range(5000):
            svc.tick()
        for twin in svc.twins.values():
            self.assertLessEqual(len(twin.history["cycle"]), 400)
        self.assertLessEqual(len(svc.events), 60)

    def test_predictions_in_range(self):
        x = np.random.default_rng(0).normal(scale=5, size=(500, 2 * len(SENSOR_IDX)))
        mean, std, ridge = self.model.predict(x)
        self.assertTrue(np.all((mean >= 0) & (mean <= 125)))
        self.assertTrue(np.all(std > 0))


if __name__ == "__main__":
    unittest.main()
