"""MITRA 7 End-to-End Integration tests (assistant -> memory -> proactive -> security -> emergency stop)."""
from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.assistant import Assistant  # noqa: E402
from backend.contracts import ProactiveAlert  # noqa: E402
from backend.store import Store  # noqa: E402


class IntegrationTests(unittest.TestCase):
    def test_remember_restart_persist_and_forget_flow(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # First session: save preference via assistant command (approving explicit memory confirmation)
            s1 = Store(Path(td))
            a1 = Assistant(store=s1)
            a1.proactive.stop()
            try:
                a1.submit_command("Remember that I prefer short Telugu explanations")
                for _ in range(60):
                    if a1._review is not None:
                        a1.respond_approval(True, approval_id=a1._review["id"])
                    if not a1.running and len(a1.turns) >= 2:
                        break
                    time.sleep(0.05)
            finally:
                a1.shutdown()

            # Second session (simulated restart): preference persists in SQLite semantic memory
            s2 = Store(Path(td))
            a2 = Assistant(store=s2)
            a2.proactive.stop()
            try:
                hits = a2.memory.search("Telugu explanations", top_k=3)
                self.assertTrue(any("short Telugu explanations" in h["content"] for h in hits))

                # Forget via command (approving if confirmation requested)
                a2.submit_command("Forget short Telugu explanations")
                for _ in range(60):
                    if a2._review is not None:
                        a2.respond_approval(True, approval_id=a2._review["id"])
                    if not a2.running and len(a2.turns) >= 2:
                        break
                    time.sleep(0.05)
                self.assertFalse(any("short Telugu explanations" in m["content"].lower() for m in a2.memory.list_all()))
            finally:
                a2.shutdown()

    def test_emergency_stop_and_proactive_event_emission(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            st = Store(Path(td))
            asst = Assistant(store=st)
            asst.proactive.stop()
            try:
                events: list[dict] = []
                asst.subscribe(events.append)

                # Proactive event reaches UI subscribers
                alert = ProactiveAlert(category="battery", title="Low Battery", message="Battery at 12%", priority="high", dedupe_key="it_batt")
                self.assertTrue(asst.proactive.emit_alert(alert, bypass_quiet=True))
                self.assertTrue(any(ev.get("type") == "proactive_alert" for ev in events))

                # Prohibited command is refused safely
                asst.submit_command("powershell -ExecutionPolicy Bypass -Command whoami")
                for _ in range(60):
                    if not asst.running and len(asst.turns) >= 2:
                        break
                    time.sleep(0.05)
                self.assertTrue(any(t.get("badge") == "ERROR" for t in asst.turns))

                # Emergency stop cancels state cleanly without LLM
                asst.stop()
                self.assertTrue(asst.cancelled)
                self.assertFalse(asst.running)
                self.assertEqual(asst.snapshot()["version"], "7.0")
            finally:
                asst.shutdown()

    def test_time_intent_and_snapshot_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            st = Store(Path(td))
            asst = Assistant(store=st)
            asst.proactive.stop()
            asst.submit_command("What time is it?")
            for _ in range(30):
                if not asst.running and len(asst.turns) >= 2:
                    break
                time.sleep(0.05)
            snap = asst.snapshot()
            self.assertEqual(snap["turns"][-1]["badge"], "VERIFIED")
            for key in (
                "version", "schemaVersion", "memories", "memoryStatus",
                "suggestedPreferences", "screenAwareness", "proactive",
                "modelManager", "performance", "hardware", "approvalHistory",
            ):
                self.assertIn(key, snap)
            asst.shutdown()


if __name__ == "__main__":
    unittest.main()
