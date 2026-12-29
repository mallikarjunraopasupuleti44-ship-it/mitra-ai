"""Offline unit & integration tests for MITRA 6 (Windows)."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.assistant import Assistant  # noqa: E402
from backend.core import RiskLevel  # noqa: E402
from backend.context_engine import ContextEngine  # noqa: E402
from backend.intent_engine import parse_intents  # noqa: E402
from backend.personality import PersonalityEngine  # noqa: E402
from backend.store import Store  # noqa: E402
from backend.task_planner import build_plan, needs_user_approval  # noqa: E402
from backend.tutor import Tutor  # noqa: E402
from backend import automation  # noqa: E402
from server import MitraServer  # noqa: E402


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name))

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def test_notes_and_secret_blocking(self) -> None:
        self.store.save_note("I prefer dark mode")
        self.assertEqual(len(self.store.notes()), 1)
        self.assertFalse(Store.allowed("my password is 12345"))
        self.assertFalse(Store.allowed("sk-1234567890abcdef"))
        self.assertFalse(Store.allowed("call 9876543210"))
        self.assertFalse(Store.allowed_path("C:/proj/.env"))

    def test_aliases_projects_and_export(self) -> None:
        self.store.save_alias("work mode", "Open VS Code")
        hit = self.store.resolve_alias("Work Mode!")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["command"], "Open VS Code")

        self.store.save_project("main project", self.tmp.name)
        proj = self.store.project("main project")
        self.assertIsNotNone(proj)

        snap = self.store.export_snapshot()
        self.assertEqual(len(snap["aliases"]), 1)
        self.assertEqual(len(snap["projects"]), 1)


class IntentEngineTests(unittest.TestCase):
    def test_english_and_telugu_intents(self) -> None:
        _, i1 = parse_intents("Hey Mitra, Chrome open chey")
        self.assertEqual(i1[0].kind, "openApp")
        self.assertEqual(i1[0].data["name"], "Google Chrome")

        _, i2 = parse_intents("Mitra, Safari open chey")
        self.assertEqual(i2[0].kind, "openApp")
        self.assertEqual(i2[0].data["name"], "Google Chrome")

        _, i3 = parse_intents("Naaku Java explain chey")
        self.assertEqual(i3[0].kind, "teach")
        self.assertEqual(i3[0].data["topic"], "java")

        _, i4 = parse_intents("Volume penchu")
        self.assertEqual(i4[0].kind, "volume")
        self.assertEqual(i4[0].data["action"], "up")

        _, i5 = parse_intents("Downloads folder chupinchu")
        self.assertEqual(i5[0].kind, "openFolder")
        self.assertEqual(i5[0].data["target"], "downloads")

        _, i6 = parse_intents("Open WhatsApp and open Sundari chat and send hi")
        self.assertEqual(i6[0].kind, "whatsAppWorkflow")
        self.assertEqual(i6[0].data["contact"], "Sundari")
        self.assertEqual(i6[0].data["message"], "hi")

        _, i7 = parse_intents("Sundari ki good morning message pettu")
        self.assertEqual(i7[0].kind, "whatsAppWorkflow")
        self.assertEqual(i7[0].data["contact"], "Sundari")
        self.assertEqual(i7[0].data["message"], "good morning")

    def test_safety_and_compounds(self) -> None:
        _, i_neg = parse_intents("Don't open Chrome")
        self.assertEqual(i_neg[0].kind, "negatedInstruction")

        _, i_blk = parse_intents("rm -rf C:\\Users")
        self.assertEqual(i_blk[0].kind, "prohibited")

        _, i_chain = parse_intents("open notepad; whoami")
        self.assertEqual(i_chain[0].kind, "prohibited")

        _, i_cmp = parse_intents("Open my project and run it")
        self.assertEqual(len(i_cmp), 2)
        self.assertEqual([x.kind for x in i_cmp], ["openFolder", "runProjectCommand"])

        _, i_te_cmp = parse_intents("Na project open chesi run chey")
        self.assertEqual(len(i_te_cmp), 2)


class PlannerAndTutorTests(unittest.TestCase):
    def test_whatsapp_requires_approval(self) -> None:
        _, intents = parse_intents("Send hi to Riya on WhatsApp")
        plan = build_plan("Send hi to Riya on WhatsApp", intents, ContextEngine(), None, None)
        self.assertEqual(plan.max_risk, RiskLevel.HIGH)
        self.assertTrue(needs_user_approval(plan.steps[-1], True, True, True))

    def test_tutor_curriculum(self) -> None:
        p = PersonalityEngine()
        res = Tutor.deliver("java loops", "explain", 0, "Teacher", "Telugu + English", p)
        self.assertTrue(res["supported"])
        self.assertIn("for (int i = 1", res["reply"])
        quiz = Tutor.deliver("java", "quiz", res["nextStep"], "Teacher", "English", p)
        self.assertIn("Hint:", quiz["reply"])


class WorkspaceTests(unittest.TestCase):
    def test_organize_and_undo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            f1 = root / "doc.pdf"
            f2 = root / "pic.png"
            f1.write_text("pdf")
            f2.write_text("png")
            moves = automation.propose_organize_folder(root)
            self.assertEqual(len(moves), 2)
            undo = automation.apply_file_moves(moves)
            self.assertTrue((root / "PDFs" / "doc.pdf").exists())
            self.assertTrue((root / "Images" / "pic.png").exists())
            automation.apply_file_moves(undo)
            self.assertTrue(f1.exists() and f2.exists())


class ServerSmokeTests(unittest.TestCase):
    def test_http_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td))
            assistant = Assistant(store=store)
            server = MitraServer(("127.0.0.1", 0), assistant)
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=3) as r:
                    data = json.loads(r.read().decode())
                    self.assertTrue(data["ok"])
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=3) as r:
                    state = json.loads(r.read().decode())
                    self.assertEqual(len(state["allStages"]), 11)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3) as r:
                    html = r.read().decode()
                    self.assertIn("MITRA", html)
                # Submit command & verify response
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/command",
                    data=json.dumps({"text": "Explain Java"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3) as r:
                    self.assertTrue(json.loads(r.read().decode())["accepted"])
                import time
                for _ in range(25):
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=3) as r:
                        st = json.loads(r.read().decode())
                        if not st["running"] and len(st["turns"]) >= 2:
                            break
                    time.sleep(0.1)
                self.assertEqual(st["turns"][-1]["badge"], "STUDY")
            finally:
                server.shutdown()
                assistant.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
