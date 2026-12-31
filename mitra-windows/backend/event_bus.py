"""Thread-safe typed EventBus for MITRA 7 subsystems with bounded history and redaction."""
from __future__ import annotations

import collections
import logging
import threading
from typing import Any, Callable

from .contracts import EventEnvelope

logger = logging.getLogger("mitra.events")


class EventBus:
    def __init__(self, history_limit: int = 200) -> None:
        self._lock = threading.RLock()
        self._handlers: dict[str, list[Callable[[EventEnvelope], None]]] = {}
        self._history: collections.deque[EventEnvelope] = collections.deque(maxlen=max(10, history_limit))

    def subscribe(self, topic: str, handler: Callable[[EventEnvelope], None]) -> Callable[[], None]:
        """Subscribe to an exact topic or '*' wildcard; returns an unsubscribe callback."""
        with self._lock:
            self._handlers.setdefault(topic, []).append(handler)

        def _unsub() -> None:
            self.unsubscribe(topic, handler)

        return _unsub

    def unsubscribe(self, topic: str, handler: Callable[[EventEnvelope], None]) -> None:
        with self._lock:
            bucket = self._handlers.get(topic)
            if bucket and handler in bucket:
                bucket.remove(handler)

    def publish(self, topic: str, payload: dict[str, Any] | None = None, source: str = "core") -> EventEnvelope:
        env = EventEnvelope(topic=topic, payload=dict(payload or {}), source=source)
        with self._lock:
            self._history.append(env)
            targets = list(self._handlers.get(topic, ())) + list(self._handlers.get("*", ()))
        for fn in targets:
            try:
                fn(env)
            except Exception as exc:
                logger.debug("EventBus handler error for %s: %s", topic, exc)
        return env

    def recent(self, topic: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._history)
        if topic:
            items = [e for e in items if e.topic == topic]
        return [e.to_dict() for e in items[-max(1, limit) :]]

    def clear_history(self) -> None:
        with self._lock:
            self._history.clear()
