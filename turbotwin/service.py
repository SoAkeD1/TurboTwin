"""The live system: physical fleet <-> bus <-> twins <-> controller, ticking in a background thread.

Data path:     engine.step() -> bus "fleet/<id>/telemetry" -> EngineTwin.ingest -> MaintenancePolicy
Control path:  policy or operator -> bus "fleet/<id>/command" -> engine.set_load / maintenance
"""
from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

from .bus import MessageBus
from .controller import MaintenancePolicy
from .models import TwinModel
from .physical import EngineSimulator
from .twin import EngineTwin

REPLACE_AFTER_TICKS = 8  # a failed engine sits on the ground this long, then a spare is installed
SEVERITY = {"WARMING_UP": 0, "HEALTHY": 1, "PLAN_MAINTENANCE": 2, "CRITICAL": 3, "FAILED": 4}


class TwinService:
    def __init__(self, model: TwinModel, n_engines: int = 6, seed: int = 42, speed: float = 2.0):
        self.model = model
        self.rng = np.random.default_rng(seed)
        self.bus = MessageBus()
        self.policy = MaintenancePolicy()
        self.speed = speed  # cycles per second
        self.lock = threading.RLock()
        self.engines: dict[int, EngineSimulator] = {}
        self.twins: dict[int, EngineTwin] = {}
        self.down_ticks: dict[int, int] = {}
        self.events: deque = deque(maxlen=60)
        self.stats = {"cycles": 0, "failures": 0, "maintenance": 0, "derates": 0, "auto_derates": 0,
                      "auto_maintenance": 0, "unused_life_at_maintenance": 0.0}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

        self.bus.subscribe("fleet/+/telemetry", self._on_telemetry)
        self.bus.subscribe("fleet/+/command", self._on_command)
        for unit in range(1, n_engines + 1):
            self._install(unit, prewarm=True)

    # ---------- fleet management ----------
    def _install(self, unit: int, prewarm: bool = False) -> None:
        eng = EngineSimulator(unit, self.rng)
        twin = EngineTwin(unit, self.model)
        self.engines[unit], self.twins[unit] = eng, twin
        self.down_ticks.pop(unit, None)
        if prewarm:  # start mid-life so the demo has engines in every state
            for _ in range(int(self.rng.uniform(0.15, 0.85) * eng.life)):
                row = eng.step()
                twin.ingest(row, eng.true_rul())
            twin.state["status"], _ = self.policy.evaluate(twin.state)

    def _log(self, unit: int, kind: str, text: str) -> None:
        self.events.appendleft({"t": time.strftime("%H:%M:%S"), "unit": unit, "kind": kind, "text": text})

    # ---------- bus handlers ----------
    def _on_telemetry(self, topic: str, msg: dict) -> None:
        unit = msg["unit"]
        twin = self.twins[unit]
        st = twin.ingest(msg["row"], msg["true_rul"])
        st["failed"] = msg["failed"]
        prev = st.get("status")
        status, commands = self.policy.evaluate(st)
        # Latch: an alert only escalates until maintenance installs a fresh twin. Without this,
        # a derate (which raises RUL at the new load) would flip CRITICAL back to PLAN and spam alerts.
        if SEVERITY.get(prev, 0) > SEVERITY[status]:
            status = prev
        st["status"] = status
        if status != prev and status in ("PLAN_MAINTENANCE", "CRITICAL", "FAILED"):
            kind = "fail" if status == "FAILED" else "warn"
            self._log(unit, kind, f"{status.replace('_', ' ').lower()} at cycle {st['cycle']}, "
                                  f"RUL {st['rul']:.0f} (low {st['rul_low']:.0f})")
        for cmd in commands:
            self.stats["auto_maintenance" if cmd["action"] == "maintain" else "auto_derates"] += 1
            self.bus.publish(f"fleet/{unit}/command", {**cmd, "source": "controller"})

    def _on_command(self, topic: str, cmd: dict) -> None:
        unit = int(topic.split("/")[1])
        action = cmd["action"]
        if action == "maintain":
            self.stats["maintenance"] += 1
            left = self.engines[unit].true_rul()
            self.stats["unused_life_at_maintenance"] += left
            self._install(unit)
            self._log(unit, "ok", f"maintenance done by {cmd.get('source', 'operator')}"
                                  + (f" ({cmd['reason']})" if cmd.get("reason") else "")
                                  + f"; engine had {left:.0f} true cycles left")
        elif action in ("derate", "normal"):
            load = cmd.get("load", 0.8) if action == "derate" else 1.0
            self.engines[unit].set_load(load)
            if action == "derate":
                self.stats["derates"] += 1
            self._log(unit, "info", f"throttle set to {load:.0%} by {cmd.get('source', 'operator')}"
                                    + (f": {cmd['reason']}" if cmd.get("reason") else ""))

    # ---------- simulation loop ----------
    def tick(self) -> None:
        with self.lock:
            self.stats["cycles"] += 1
            for unit, eng in list(self.engines.items()):
                if eng.failed:
                    self.down_ticks[unit] = self.down_ticks.get(unit, 0) + 1
                    if self.down_ticks[unit] >= REPLACE_AFTER_TICKS:
                        self._install(unit)
                        self._log(unit, "info", "spare engine installed after unplanned failure")
                    continue
                row = eng.step()
                if eng.failed:
                    self.stats["failures"] += 1
                self.bus.publish(f"fleet/{unit}/telemetry",
                                 {"unit": unit, "row": row, "true_rul": eng.true_rul(), "failed": eng.failed})

    def _run(self) -> None:
        while not self._stop.is_set():
            start = time.time()
            self.tick()
            self._stop.wait(max(0.0, 1.0 / max(self.speed, 0.1) - (time.time() - start)))

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    # ---------- API surface ----------
    def command(self, unit: int, action: str) -> None:
        if unit not in self.engines or action not in ("maintain", "derate", "normal"):
            raise ValueError("unknown engine or action")
        with self.lock:
            self.bus.publish(f"fleet/{unit}/command", {"action": action, "load": self.policy.derate_load,
                                                       "source": "operator"})

    def configure(self, cfg: dict) -> None:
        with self.lock:
            if "auto_derate" in cfg:
                self.policy.auto_derate = bool(cfg["auto_derate"])
            if "auto_maintain" in cfg:
                self.policy.auto_maintain = bool(cfg["auto_maintain"])
            if "speed" in cfg:
                self.speed = float(np.clip(float(cfg["speed"]), 0.5, 20.0))

    def snapshot(self) -> dict:
        with self.lock:
            engines = []
            for unit in sorted(self.twins):
                s = self.twins[unit].snapshot()
                s["true_rul"] = round(self.engines[unit].true_rul(), 1)  # simulator truth, shown for validation
                engines.append(s)
            counts = {}
            for e in engines:
                counts[e.get("status", "WARMING_UP")] = counts.get(e.get("status", "WARMING_UP"), 0) + 1
            return {
                "config": {"auto_derate": self.policy.auto_derate, "auto_maintain": self.policy.auto_maintain,
                           "speed": self.speed,
                           "plan_threshold": self.policy.plan_threshold,
                           "critical_threshold": self.policy.critical_threshold},
                "stats": {**self.stats, "messages": self.bus.published, "status_counts": counts},
                "engines": engines,
                "events": list(self.events),
            }
