"""Opt-in Event-Driven Proactive Intelligence Engine for MITRA 7.

Monitors user-approved signals and suggests (never silently runs high-impact actions):
- Low battery (<15% unplugged)
- High CPU usage (>85%)
- High memory usage (>88%)
- Low disk space (<15 GiB free)
- Upcoming manually saved reminders (within 10 minutes)
- Stalled running tasks (>5 min without update)

Includes quiet hours, focus mode, per-category cooldowns, duplicate prevention,
rate limiting, and notification history. Never inspects sensitive screen content.
"""
from __future__ import annotations

import collections
import threading
import time
from datetime import datetime
from typing import Any, Callable

from . import automation
from .contracts import ProactiveAlert
from .store import Store


class ProactiveEngine:
    def __init__(
        self,
        store: Store,
        on_alert: Callable[[ProactiveAlert], None],
        enabled: bool = True,
    ) -> None:
        self.store = store
        self.on_alert = on_alert
        self.enabled = bool(enabled)
        self.focus_mode = False
        self.quiet_start_hour = 23  # 11 PM
        self.quiet_end_hour = 7  # 7 AM
        self.cooldown_seconds = 900.0  # 15 minutes per dedupe key
        self.max_per_hour = 10
        self.poll_seconds = 30.0
        self.subscriptions: dict[str, bool] = {
            "battery": True,
            "memory": True,
            "cpu": True,
            "disk": True,
            "reminders": True,
            "stalled_tasks": True,
        }

        self._lock = threading.RLock()
        self._last_sent: dict[str, float] = {}
        self._sent_times: collections.deque[float] = collections.deque(maxlen=60)
        self._history: collections.deque[dict[str, Any]] = collections.deque(maxlen=50)
        self._stop = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop = True

    def configure(self, **kwargs: Any) -> dict[str, Any]:
        with self._lock:
            if "enabled" in kwargs:
                self.enabled = bool(kwargs["enabled"])
            if "focus_mode" in kwargs:
                self.focus_mode = bool(kwargs["focus_mode"])
            if "quiet_start_hour" in kwargs:
                self.quiet_start_hour = max(0, min(23, int(kwargs["quiet_start_hour"])))
            if "quiet_end_hour" in kwargs:
                self.quiet_end_hour = max(0, min(23, int(kwargs["quiet_end_hour"])))
            if "cooldown_seconds" in kwargs:
                self.cooldown_seconds = max(30.0, float(kwargs["cooldown_seconds"]))
            if "subscriptions" in kwargs and isinstance(kwargs["subscriptions"], dict):
                for k, v in kwargs["subscriptions"].items():
                    if k in self.subscriptions:
                        self.subscriptions[k] = bool(v)
        return self.status()

    def _in_quiet_hours(self, now: datetime | None = None) -> bool:
        dt = now or datetime.now()
        h = dt.hour
        s, e = self.quiet_start_hour, self.quiet_end_hour
        if s == e:
            return False
        if s < e:
            return s <= h < e
        return h >= s or h < e

    def emit_alert(self, alert: ProactiveAlert, bypass_quiet: bool = False) -> bool:
        """Apply focus/quiet hours, cooldown, dedupe, and hourly rate limit before dispatching."""
        now_ts = time.time()
        with self._lock:
            if not self.enabled:
                return False
            if self.focus_mode and alert.priority != "high":
                return False
            if not bypass_quiet and self._in_quiet_hours() and alert.priority != "high":
                return False
            if not self.subscriptions.get(alert.category, True):
                return False
            key = alert.dedupe_key or f"{alert.category}:{alert.title}"
            last = self._last_sent.get(key, 0.0)
            if now_ts - last < self.cooldown_seconds:
                return False
            # Hourly rate limit
            cutoff = now_ts - 3600.0
            while self._sent_times and self._sent_times[0] < cutoff:
                self._sent_times.popleft()
            if len(self._sent_times) >= self.max_per_hour and alert.priority != "high":
                return False
            self._last_sent[key] = now_ts
            self._sent_times.append(now_ts)
            self._history.append(alert.to_dict())

        try:
            self.on_alert(alert)
        except Exception:
            pass
        return True

    def evaluate_snapshot(self, telemetry: dict[str, Any], now: datetime | None = None) -> list[ProactiveAlert]:
        """Evaluate a telemetry/reminders/tasks snapshot and dispatch eligible suggestions."""
        dt = now or datetime.now()
        fired: list[ProactiveAlert] = []

        batt = telemetry.get("batteryPercent")
        power = str(telemetry.get("powerSourceLabel") or "").lower()
        if batt is not None and int(batt) < 15 and "plug" not in power and "ac" not in power:
            a = ProactiveAlert(
                category="battery",
                title="Low Battery",
                message=f"Your battery is at {int(batt)}%. Plug in your charger to avoid losing active work.",
                priority="high",
                suggested_action="Switch to Eco resource profile",
                dedupe_key="battery_low",
            )
            if self.emit_alert(a):
                fired.append(a)

        total_ram = float(telemetry.get("systemTotalGiB") or 0)
        used_ram = float(telemetry.get("systemUsedGiB") or 0)
        if total_ram > 0 and (used_ram / total_ram) >= 0.88:
            pct = int(round((used_ram / total_ram) * 100))
            a = ProactiveAlert(
                category="memory",
                title="High Memory Usage",
                message=f"System memory usage is at {pct}%. Would you like me to check which applications are using the most RAM?",
                priority="normal",
                suggested_action="Check top processes",
                dedupe_key="ram_high",
            )
            if self.emit_alert(a):
                fired.append(a)

        cpu = float(telemetry.get("processCPUPercent") or 0)
        if cpu >= 85.0:
            a = ProactiveAlert(
                category="cpu",
                title="High CPU Usage",
                message=f"CPU usage is elevated ({cpu:.0f}%). Switching to Eco mode may reduce background load.",
                priority="normal",
                suggested_action="Switch to Eco mode",
                dedupe_key="cpu_high",
            )
            if self.emit_alert(a):
                fired.append(a)

        disk_free = float(telemetry.get("diskFreeGiB") or 999)
        if disk_free < 15.0:
            a = ProactiveAlert(
                category="disk",
                title="Low Disk Space",
                message=f"Only {disk_free:.1f} GiB free disk space remains on your drive.",
                priority="normal",
                suggested_action="Open Downloads folder",
                dedupe_key="disk_low",
            )
            if self.emit_alert(a):
                fired.append(a)

        # Upcoming manually saved reminders within 10 minutes
        for rem in self.store.reminders(include_delivered=False):
            try:
                due = datetime.fromisoformat(rem["dueIso"])
            except ValueError:
                continue
            delta = (due - dt).total_seconds()
            if 60 <= delta <= 600:
                mins = max(1, int(round(delta / 60)))
                a = ProactiveAlert(
                    category="reminders",
                    title="Upcoming Reminder",
                    message=f"You have a reminder in {mins} minute(s): {rem['title']}.",
                    priority="normal",
                    suggested_action="View reminders",
                    dedupe_key=f"rem_soon_{rem['id']}",
                )
                if self.emit_alert(a):
                    fired.append(a)

        # Stalled active tasks (>5 min since last update)
        for task in self.store.list_tasks(15):
            if task["status"] == "running":
                try:
                    upd = datetime.fromisoformat(str(task["updatedAt"]).replace("Z", "+00:00"))
                    age = (datetime.now(upd.tzinfo) - upd).total_seconds()
                    if age > 300:
                        a = ProactiveAlert(
                            category="stalled_tasks",
                            title="Task May Be Stalled",
                            message=f"Task '{task['title']}' has been running for {int(age // 60)} minutes without progress.",
                            priority="normal",
                            suggested_action="Pause or inspect task",
                            dedupe_key=f"stalled_{task['id']}",
                        )
                        if self.emit_alert(a):
                            fired.append(a)
                except Exception:
                    continue
        return fired

    def _loop(self) -> None:
        while not self._stop:
            try:
                if self.enabled:
                    self.evaluate_snapshot(automation.telemetry_snapshot())
            except Exception:
                pass
            time.sleep(self.poll_seconds)

    def history(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            return list(reversed(list(self._history)[-max(1, limit) :]))

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self.enabled,
                "focusMode": self.focus_mode,
                "quietHours": f"{self.quiet_start_hour:02d}:00–{self.quiet_end_hour:02d}:00",
                "cooldownSeconds": int(self.cooldown_seconds),
                "subscriptions": dict(self.subscriptions),
                "history": self.history(15),
            }
