"""A small in-process publish/subscribe bus with MQTT-style topics.

Topics look like "fleet/3/telemetry"; subscriptions may use "+" for one level
("fleet/+/command") or a trailing "#" for any remainder ("fleet/#").
Swapping this for a real MQTT broker (e.g. Mosquitto + paho-mqtt) only
changes this file.
"""
from __future__ import annotations

import threading
from collections import defaultdict
from typing import Any, Callable


def topic_matches(pattern: str, topic: str) -> bool:
    p, t = pattern.split("/"), topic.split("/")
    if p[-1] == "#":
        head = p[:-1]
        return len(t) >= len(head) and all(a in ("+", b) for a, b in zip(head, t))
    return len(p) == len(t) and all(a in ("+", b) for a, b in zip(p, t))


class MessageBus:
    def __init__(self):
        self._subs: dict[str, list[Callable[[str, Any], None]]] = defaultdict(list)
        self._lock = threading.RLock()
        self.published = 0

    def subscribe(self, pattern: str, callback: Callable[[str, Any], None]) -> None:
        with self._lock:
            self._subs[pattern].append(callback)

    def publish(self, topic: str, payload: Any) -> None:
        with self._lock:
            targets = [cb for pat, cbs in self._subs.items() if topic_matches(pat, topic) for cb in cbs]
            self.published += 1
        for cb in targets:
            cb(topic, payload)
