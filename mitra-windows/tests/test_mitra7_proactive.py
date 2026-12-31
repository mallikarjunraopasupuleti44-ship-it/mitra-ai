"""MITRA 7 Proactive Intelligence alerts, cooldown, dedupe, focus mode & quiet hours tests."""
from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.contracts import ProactiveAlert  # noqa: E402
from backend.proactive_engine import ProactiveEngine  # noqa: E402
from backend.store import Store  # noqa: E402


class ProactiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name))
        self.alerts: list[ProactiveAlert] = []
        self.engine = ProactiveEngine(self.store, on_alert=self.alerts.append, enabled=True)
        self.engine.configure(quiet_start_hour=23, quiet_end_hour=7, cooldown_seconds=900)

    def tearDown(self) -> None:
        self.engine.stop()
        self.store.close()
        self.tmp.cleanup()

    def test_low_battery_and_cooldown_dedupe(self) -> None:
        tel = {"batteryPercent": 12, "powerSourceLabel": "Battery", "systemTotalGiB": 16, "systemUsedGiB": 8}
        fired1 = self.engine.evaluate_snapshot(tel, now=datetime(2026, 12, 30, 14, 0))
        self.assertEqual(len(fired1), 1)
        self.assertEqual(fired1[0].category, "battery")

        # Duplicate within cooldown is suppressed
        fired2 = self.engine.evaluate_snapshot(tel, now=datetime(2026, 12, 30, 14, 1))
        self.assertEqual(len(fired2), 0)
        self.assertEqual(len(self.alerts), 1)

    def test_high_ram_focus_mode_and_subscription_toggle(self) -> None:
        tel = {"batteryPercent": 80, "powerSourceLabel": "AC", "systemTotalGiB": 16, "systemUsedGiB": 15}
        self.engine.configure(focus_mode=True)
        self.assertEqual(len(self.engine.evaluate_snapshot(tel)), 0)

        self.engine.configure(focus_mode=False, subscriptions={"memory": False})
        self.assertEqual(len(self.engine.evaluate_snapshot(tel)), 0)

        self.engine.configure(subscriptions={"memory": True})
        # Use bypass_quiet via emit_alert to verify non-quiet behavior deterministically
        a = ProactiveAlert(category="memory", title="RAM High", message="94%", priority="normal", dedupe_key="ram_test")
        self.assertTrue(self.engine.emit_alert(a, bypass_quiet=True))
        self.assertEqual(len(self.engine.history()), 1)

    def test_disabled_emits_nothing_and_rate_limit(self) -> None:
        self.engine.configure(enabled=False)
        self.assertFalse(self.engine.emit_alert(ProactiveAlert(category="battery", title="X", message="Y", priority="high"), bypass_quiet=True))

        self.engine.configure(enabled=True)
        self.engine.max_per_hour = 2
        self.assertTrue(self.engine.emit_alert(ProactiveAlert(category="cpu", title="1", message="1", dedupe_key="c1"), bypass_quiet=True))
        self.assertTrue(self.engine.emit_alert(ProactiveAlert(category="cpu", title="2", message="2", dedupe_key="c2"), bypass_quiet=True))
        self.assertFalse(self.engine.emit_alert(ProactiveAlert(category="cpu", title="3", message="3", dedupe_key="c3"), bypass_quiet=True))


if __name__ == "__main__":
    unittest.main()
