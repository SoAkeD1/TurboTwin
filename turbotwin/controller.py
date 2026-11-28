"""Decision layer: turns twin state into a status and commands for the physical engine.

This is the twin-to-physical half of the loop. Decisions use the pessimistic
end of the band (rul_low), so uncertainty makes the controller act earlier,
never later.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class MaintenancePolicy:
    plan_threshold: float = 60.0      # cycles: schedule a shop visit
    critical_threshold: float = 25.0  # cycles: act now
    auto_derate: bool = True          # cut throttle automatically when critical
    derate_load: float = 0.8
    auto_maintain: bool = True        # send the engine to the shop automatically ...
    maintain_threshold: float = 10.0  # ... when the pessimistic RUL reaches this many cycles

    def evaluate(self, state: dict) -> tuple[str, list[dict]]:
        if state.get("failed"):
            return "FAILED", []
        if not state.get("warm"):
            return "WARMING_UP", []
        low = state["rul_low"]
        if low > self.plan_threshold:
            return "HEALTHY", []
        if low > self.critical_threshold:
            return "PLAN_MAINTENANCE", []
        commands = []
        if self.auto_maintain and low <= self.maintain_threshold:
            return "CRITICAL", [{"action": "maintain",
                                 "reason": f"rul_low {low:.0f} <= {self.maintain_threshold:.0f} cycles"}]
        if self.auto_derate and state["load"] > self.derate_load + 1e-6:
            commands.append({"action": "derate", "load": self.derate_load,
                             "reason": f"rul_low {low:.0f} <= {self.critical_threshold:.0f} cycles"})
        return "CRITICAL", commands
