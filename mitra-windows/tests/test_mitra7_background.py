"""MITRA 7 API-First Background Execution, Connectors & Non-Interruption Acceptance Tests."""
from __future__ import annotations

import ctypes
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.assistant import Assistant  # noqa: E402
from backend.background_executor import BackgroundExecutor, run_hidden_subprocess  # noqa: E402
from backend.connection_manager import ConnectionManager  # noqa: E402
from backend.connectors import CalendarConnector, GitHubConnector, GmailConnector, MessageStatus, OutlookConnector, WhatsAppConnector  # noqa: E402
from backend.execution_router import ExecutionMode, ExecutionRouter, ExecutionStrategy  # noqa: E402
from backend.headless_browser import HeadlessBrowserEngine  # noqa: E402
from backend.intent_engine import parse_intents  # noqa: E402
from backend.store import Store  # noqa: E402


class _FakeKeyring:
    def __init__(self) -> None:
        self._mem: dict[tuple[str, str], str] = {}

    def set_password(self, svc: str, user: str, val: str) -> None:
        self._mem[(svc, user)] = val

    def get_password(self, svc: str, user: str) -> str | None:
        return self._mem.get((svc, user))

    def delete_password(self, svc: str, user: str) -> None:
        self._mem.pop((svc, user), None)


class BackgroundArchitectureTests(unittest.TestCase):
    def test_execution_router_priority_and_no_silent_visible_fallback(self) -> None:
        d1 = ExecutionRouter.select(
            [ExecutionStrategy.VISIBLE_AUTOMATION, ExecutionStrategy.HEADLESS_BROWSER, ExecutionStrategy.OFFICIAL_API],
            mode=ExecutionMode.BACKGROUND_FIRST,
        )
        self.assertTrue(d1.allowed)
        self.assertEqual(d1.strategy, ExecutionStrategy.OFFICIAL_API)
        self.assertFalse(d1.needs_visible_consent)

        d2 = ExecutionRouter.select([ExecutionStrategy.VISIBLE_AUTOMATION], mode=ExecutionMode.BACKGROUND_FIRST)
        self.assertFalse(d2.allowed)
        self.assertTrue(d2.needs_visible_consent)

        d3 = ExecutionRouter.select([ExecutionStrategy.VISIBLE_AUTOMATION], mode=ExecutionMode.BACKGROUND_ONLY)
        self.assertFalse(d3.allowed)
        self.assertFalse(d3.needs_visible_consent)
        self.assertIn("BACKGROUND ONLY", d3.reason)

        d4 = ExecutionRouter.select([ExecutionStrategy.VISIBLE_AUTOMATION], mode=ExecutionMode.INTERACTIVE)
        self.assertTrue(d4.allowed)
        self.assertEqual(d4.strategy, ExecutionStrategy.VISIBLE_AUTOMATION)

    def test_hidden_subprocess_and_non_interruption(self) -> None:
        fg_before = ctypes.windll.user32.GetForegroundWindow()
        class _PT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
        pt_before = _PT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt_before))

        res = run_hidden_subprocess([sys.executable, "-c", "print('bg-ok')"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["stdout"].strip(), "bg-ok")

        fg_after = ctypes.windll.user32.GetForegroundWindow()
        pt_after = _PT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt_after))
        self.assertEqual(fg_before, fg_after)
        self.assertEqual((pt_before.x, pt_before.y), (pt_after.x, pt_after.y))

    def test_background_executor_resource_lock_dependency_and_cancel(self) -> None:
        ex = BackgroundExecutor(max_workers=3)
        try:
            order: list[str] = []
            active = {"n": 0, "max_overlap": 0}
            mu = threading.Lock()

            def locked_job(label: str):
                def _fn(_tok):
                    with mu:
                        active["n"] += 1
                        active["max_overlap"] = max(active["max_overlap"], active["n"])
                        order.append(f"start-{label}")
                    time.sleep(0.06)
                    with mu:
                        order.append(f"end-{label}")
                        active["n"] -= 1
                    return label
                return _fn

            j1 = ex.submit("Job 1", locked_job("1"), resource_key="file:a")
            j2 = ex.submit("Job 2", locked_job("2"), resource_key="file:a", depends_on=[j1.job_id])
            ex.wait(j2.job_id, timeout=5)
            self.assertEqual(active["max_overlap"], 1)
            self.assertEqual(order, ["start-1", "end-1", "start-2", "end-2"])

            # Cooperative cancellation
            jc = ex.submit("Long Job", lambda tok: (time.sleep(0.25) if not tok.cancelled else None))
            self.assertTrue(ex.cancel(jc.job_id))
            ex.wait(jc.job_id, timeout=3)
            self.assertEqual(jc.status, "cancelled")
        finally:
            ex.shutdown()

    def test_connection_manager_no_sqlite_secrets_and_whatsapp_flow(self) -> None:
        fake_kr = _FakeKeyring()
        with tempfile.TemporaryDirectory() as td, patch.dict(sys.modules, {"keyring": fake_kr}):
            st = Store(Path(td))
            cm = ConnectionManager(st)
            try:
                cm.connect("whatsapp", "Business", secrets_dict={"phone_number_id": "12345", "access_token": "SECRET_TOKEN_XYZ"})
                # Verify secret is NEVER stored in SQLite
                raw_db = (Path(td) / "local.sqlite").read_bytes()
                self.assertNotIn(b"SECRET_TOKEN_XYZ", raw_db)

                # Telugu + English WhatsApp commands parse cleanly
                _, i_te = parse_intents("Sathvika ki WhatsApp lo Hi message pampinchu")
                self.assertEqual(i_te[0].kind, "whatsAppWorkflow")
                self.assertEqual(i_te[0].data["contact"], "Sathvika")
                self.assertEqual(i_te[0].data["message"], "Hi")

                # Ambiguous contact mapping triggers clarification
                cm.save_contact_mapping("whatsapp", "Sathvika Home", "+919876543210")
                cm.save_contact_mapping("whatsapp", "Sathvika College", "+919111222333")
                sent_calls: list[dict] = []

                def fake_http(_url, payload, _hdrs, _to):
                    sent_calls.append(payload)
                    return {"messages": [{"id": "wamid.TEST123"}]}

                wa = WhatsAppConnector(cm, http_fn=fake_http)
                matches, status = wa.resolve_recipient("Sathvika")
                self.assertEqual(status, "ambiguous")
                self.assertEqual(len(matches), 2)

                # Unique send -> ACCEPTED (never falsely claims DELIVERED!) + deduplicates retries
                r1 = wa.send_message("+919876543210", "Hi")
                self.assertTrue(r1.ok)
                self.assertEqual(r1.status, MessageStatus.ACCEPTED.value)
                self.assertFalse(r1.data["deliveryVerified"])
                self.assertEqual(len(sent_calls), 1)

                r2 = wa.send_message("+919876543210", "Hi")
                self.assertTrue(r2.ok)
                self.assertTrue(r2.data.get("deduplicated"))
                self.assertEqual(len(sent_calls), 1)

                # Disconnect/revoke removes stored credentials
                cm.disconnect("whatsapp", delete_credentials=True)
                self.assertFalse(cm.get_connection("whatsapp")["connected"])
                r3 = wa.send_message("+919876543210", "Hello after revoke")
                self.assertFalse(r3.ok)
                self.assertEqual(r3.status, "unsupported_not_connected")
            finally:
                st.close()

    def test_gmail_outlook_calendar_github_connectors_and_headless_status(self) -> None:
        fake_kr = _FakeKeyring()
        with tempfile.TemporaryDirectory() as td, patch.dict(sys.modules, {"keyring": fake_kr}):
            st = Store(Path(td))
            cm = ConnectionManager(st)
            try:
                cm.connect("gmail", "me@gmail.com", secrets_dict={"access_token": "tok_g"})
                cm.connect("outlook", "me@outlook.com", secrets_dict={"access_token": "tok_o"})
                cm.connect("calendar", "cal", secrets_dict={"access_token": "tok_c"})
                cm.connect("github", "gh", secrets_dict={"access_token": "tok_gh"})

                gm = GmailConnector(cm, http_fn=lambda m, u, b, h, t: {"messages": [{"id": "m1"}]} if "GET" == m else {"id": "sent1"})
                self.assertTrue(gm.search_emails("inbox").ok)
                self.assertEqual(gm.send_email("a@b.com", "Hi", "Body").status, MessageStatus.ACCEPTED.value)

                ol = OutlookConnector(cm, http_fn=lambda m, u, b, h, t: {"value": [{"id": "o1", "subject": "Test", "bodyPreview": "Hello"}]})
                self.assertTrue(ol.search_emails("test").ok)

                cal = CalendarConnector(cm, http_fn=lambda m, u, b, h, t: {"items": [{"id": "e1", "summary": "Standup", "start": {"dateTime": "2026-12-31T10:00:00Z"}}]})
                self.assertTrue(cal.list_events().ok)

                gh = GitHubConnector(cm, http_fn=lambda m, u, b, h, t: [{"full_name": "me/mitra-ai", "private": False, "html_url": "https://github.com/me/mitra-ai"}])
                self.assertTrue(gh.list_repos().ok)

                hb = HeadlessBrowserEngine(profile_dir=Path(td) / "prof")
                hb_st = hb.status()
                self.assertTrue(hb_st["isolatedProfile"])
                self.assertTrue(hb_st["headlessDefault"])
                self.assertTrue(hb_st["playwrightInstalled"])
            finally:
                st.close()

    def test_assistant_background_only_refuses_visible_whatsapp(self) -> None:
        fake_kr = _FakeKeyring()
        with tempfile.TemporaryDirectory() as td, patch.dict(sys.modules, {"keyring": fake_kr}):
            st = Store(Path(td))
            asst = Assistant(store=st)
            asst.proactive.stop()
            try:
                asst.set_preference("execution_mode", "background_only")
                with patch("backend.automation.launch_app") as m_launch, patch("backend.automation.handoff_whatsapp_message") as m_hand:
                    asst.submit_command("Send Hi to Sathvika on WhatsApp")
                    for _ in range(80):
                        if asst._review is not None:
                            asst.respond_approval(True, approval_id=asst._review["id"])
                        if not asst.running and len(asst.turns) >= 2:
                            break
                        time.sleep(0.05)
                    m_launch.assert_not_called()
                    m_hand.assert_not_called()
                    self.assertTrue(any("BACKGROUND ONLY" in t["text"] for t in asst.turns))
            finally:
                asst.shutdown()


if __name__ == "__main__":
    unittest.main()
