"""Offline unit & integration tests for MITRA 7 (Windows) — Regression + Native Desktop + Agent."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import automation, secrets_store  # noqa: E402
from backend.agent_engine import AgentEngine  # noqa: E402
from backend.assistant import Assistant  # noqa: E402
from backend.context_engine import ContextEngine  # noqa: E402
from backend.core import MitraProblem, RiskLevel  # noqa: E402
from backend.intent_engine import parse_intents  # noqa: E402
from backend.personality import PersonalityEngine  # noqa: E402
from backend.store import Store  # noqa: E402
from backend.task_planner import build_plan, needs_user_approval  # noqa: E402
from backend.task_runner import cron_matches  # noqa: E402
from backend.tools import doc_tools, system_tools  # noqa: E402
from backend.tools.registry import build_registry, tool_risk  # noqa: E402
from backend.tutor import Tutor  # noqa: E402
import desktop_shell  # noqa: E402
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

    def test_task_queue_lifecycle(self) -> None:
        t = self.store.create_task("Report", "Compare 3 laptops", schedule_cron="0 9 * * *")
        self.assertEqual(t["status"], "queued")
        self.store.upsert_task_step(t["id"], 0, "Search web", "web_search", {"query": "laptops"}, "low", "completed", "ok")
        self.store.update_task(t["id"], status="paused")
        got = self.store.get_task(t["id"])
        self.assertEqual(got["status"], "paused")
        self.assertEqual(len(got["steps"]), 1)
        self.store.update_task(t["id"], status="completed", result_summary="Done")
        self.assertEqual(self.store.get_task(t["id"])["resultSummary"], "Done")
        self.store.delete_task(t["id"])
        self.assertIsNone(self.store.get_task(t["id"]))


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

    def test_navigate_menu_and_assign_task(self) -> None:
        _, m1 = parse_intents("Click File > New Tab in Chrome")
        self.assertEqual(m1[0].kind, "navigateMenu")
        self.assertEqual(m1[0].data["path"], ["File", "New Tab"])
        self.assertEqual(m1[0].data["app"], "Chrome")

        _, t1 = parse_intents("Research top 5 AI laptops under 1 lakh")
        self.assertEqual(t1[0].kind, "assignTask")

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

    def test_contextual_target_in_app_and_chaining(self) -> None:
        # 1. open whatsapp in chrome & open whatsapp web in chrome
        _, r1 = parse_intents("open whatsapp in chrome")
        self.assertEqual(len(r1), 1)
        self.assertEqual(r1[0].kind, "openInBrowser")
        self.assertEqual(r1[0].data["browser"], "Google Chrome")
        self.assertEqual(r1[0].data["url"], "https://web.whatsapp.com")

        _, r1_web = parse_intents("open whatsapp web in chrome")
        self.assertEqual(len(r1_web), 1)
        self.assertEqual(r1_web[0].kind, "openInBrowser")
        self.assertEqual(r1_web[0].data["browser"], "Google Chrome")
        self.assertEqual(r1_web[0].data["url"], "https://web.whatsapp.com")

        # _parse_open_app must never swallow "<target> in/on/with <browser/app>"
        from backend.intent_engine import _parse_open_app
        self.assertIsNone(_parse_open_app("open whatsapp web in chrome", "open whatsapp web in chrome"))
        self.assertIsNone(_parse_open_app("open github on edge", "open github on edge"))
        self.assertIsNone(_parse_open_app("open demo with vscode", "open demo with vscode"))

        # 2. Telugu: chrome lo whatsapp open chey
        _, r2 = parse_intents("chrome lo whatsapp open chey")
        self.assertEqual(len(r2), 1)
        self.assertEqual(r2[0].kind, "openInBrowser")
        self.assertEqual(r2[0].data["browser"], "Google Chrome")
        self.assertEqual(r2[0].data["url"], "https://web.whatsapp.com")

        # 3. open new tab in the chrome
        _, r3 = parse_intents("open new tab in the chrome")
        self.assertEqual(len(r3), 1)
        self.assertEqual(r3[0].kind, "browserAction")
        self.assertEqual(r3[0].data["action"], "new_tab")
        self.assertEqual(r3[0].data["browser"], "Google Chrome")

        # 4. search java tutorial on youtube in edge
        _, r4 = parse_intents("search java tutorial on youtube in edge")
        self.assertEqual(len(r4), 1)
        self.assertEqual(r4[0].kind, "openInBrowser")
        self.assertEqual(r4[0].data["browser"], "Microsoft Edge")
        self.assertEqual(r4[0].data["url"], "https://www.youtube.com/results?search_query=java+tutorial")

        # Additional web targets, raw domain, search, incognito, tab actions
        _, r_raw = parse_intents("open openai.com in brave")
        self.assertEqual(r_raw[0].kind, "openInBrowser")
        self.assertEqual(r_raw[0].data["browser"], "Brave Browser")
        self.assertEqual(r_raw[0].data["url"], "https://openai.com")

        _, r_goog = parse_intents("google python decorators in edge")
        self.assertEqual(r_goog[0].kind, "openInBrowser")
        self.assertEqual(r_goog[0].data["browser"], "Microsoft Edge")
        self.assertEqual(r_goog[0].data["url"], "https://www.google.com/search?q=python+decorators")

        _, r_inc = parse_intents("open incognito in chrome")
        self.assertEqual(r_inc[0].kind, "browserAction")
        self.assertEqual(r_inc[0].data["action"], "incognito")
        self.assertEqual(r_inc[0].data["browser"], "Google Chrome")

        _, r_cls = parse_intents("close tab in edge")
        self.assertEqual(r_cls[0].kind, "browserAction")
        self.assertEqual(r_cls[0].data["action"], "close_tab")
        self.assertEqual(r_cls[0].data["browser"], "Microsoft Edge")

        _, r_re = parse_intents("reopen closed tab")
        self.assertEqual(r_re[0].kind, "browserAction")
        self.assertEqual(r_re[0].data["action"], "reopen_tab")
        self.assertIsNone(r_re[0].data["browser"])

        # File search still works cleanly (no collision with openInBrowser)
        _, r_fs = parse_intents("search report.pdf in downloads")
        self.assertEqual(r_fs[0].kind, "searchFiles")
        self.assertEqual(r_fs[0].data["folderHint"], "downloads")

        # open portfolio in vscode + context alias resolution
        with tempfile.TemporaryDirectory() as td:
            st = Store(Path(td))
            try:
                st.save_project("portfolio project", td)
                _, r_ed = parse_intents("open portfolio in vscode", store=st)
                self.assertEqual(r_ed[0].kind, "openInApp")
                self.assertEqual(r_ed[0].data["app"], "VS Code")
                ctx = ContextEngine()
                ctx.last_opened_app = "Google Chrome"
                plan = build_plan("open portfolio in vscode", r_ed, ctx, None, st)
                self.assertEqual(plan.steps[0].action, "openInApp")
                self.assertEqual(plan.steps[0].data["target"], td)
                self.assertEqual(plan.steps[0].risk, RiskLevel.LOW)

                # Follow-up "open another tab" infers Google Chrome from context
                _, r_tab = parse_intents("open another tab", store=st)
                p_tab = build_plan("open another tab", r_tab, ctx, None, st)
                self.assertEqual(p_tab.steps[0].action, "browserAction")
                self.assertEqual(p_tab.steps[0].data["browser"], "Google Chrome")
            finally:
                st.close()

        # 5. Compound commands (English, comma-separated, mixed, Telugu chesi)
        _, c1 = parse_intents("open whatsapp in chrome and open downloads")
        self.assertEqual([x.kind for x in c1], ["openInBrowser", "openFolder"])
        self.assertEqual(c1[0].data["browser"], "Google Chrome")
        self.assertEqual(c1[1].data["target"], "downloads")

        _, c2 = parse_intents("open chrome, set volume to 50, and open vscode")
        self.assertEqual([x.kind for x in c2], ["openApp", "volume", "openApp"])
        self.assertEqual(c2[0].data["name"], "Google Chrome")
        self.assertAlmostEqual(c2[1].data["level"], 0.5)
        self.assertEqual(c2[2].data["name"], "VS Code")

        _, c3 = parse_intents("open whatsapp in chrome and set volume to 40")
        self.assertEqual([x.kind for x in c3], ["openInBrowser", "volume"])

        _, c4 = parse_intents("open vscode and open youtube in edge")
        self.assertEqual([x.kind for x in c4], ["openApp", "openInBrowser"])
        self.assertEqual(c4[1].data["browser"], "Microsoft Edge")
        self.assertEqual(c4[1].data["url"], "https://www.youtube.com")

        _, c5 = parse_intents("chrome lo whatsapp open chesi downloads open chey")
        self.assertEqual([x.kind for x in c5], ["openInBrowser", "openFolder"])
        self.assertEqual(c5[0].data["browser"], "Google Chrome")
        self.assertEqual(c5[0].data["url"], "https://web.whatsapp.com")

        # Atomic multi-clause intents must NOT split
        _, a_wa = parse_intents("Open WhatsApp and open Sundari chat and send hi")
        self.assertEqual(len(a_wa), 1)
        self.assertEqual(a_wa[0].kind, "whatsAppWorkflow")

        _, a_rem = parse_intents("Remind me to call mom and buy milk tomorrow at 8 pm")
        self.assertEqual(len(a_rem), 1)
        self.assertEqual(a_rem[0].kind, "reminder")

        # Planner produces ordered LOW-risk steps for chained contextual commands
        plan_c = build_plan("open whatsapp in chrome and open downloads", c1, ContextEngine(), None, None)
        self.assertEqual(len(plan_c.steps), 2)
        self.assertEqual([s.action for s in plan_c.steps], ["openInBrowser", "openFolder"])
        self.assertEqual(plan_c.max_risk, RiskLevel.LOW)
        self.assertFalse(needs_user_approval(plan_c.steps[0], True, True, True))

        # URL scheme guardrail in open_url_in_browser
        with self.assertRaises(MitraProblem):
            automation.open_url_in_browser("javascript:alert(1)", "Google Chrome")


class AgentAndSecurityTests(unittest.TestCase):
    def test_ps_quote_escaping(self) -> None:
        weird = r"C:\Users\O'Brien's PC\Desktop\Mitra's Shot.png"
        self.assertEqual(automation.ps_quote(weird), r"C:\Users\O''Brien''s PC\Desktop\Mitra''s Shot.png")

    def test_shell_allowlist_and_tool_risk(self) -> None:
        self.assertTrue(system_tools.is_allowlisted_command("git status"))
        self.assertFalse(system_tools.is_allowlisted_command("Remove-Item foo.txt"))
        self.assertFalse(system_tools.is_allowlisted_command("git status; whoami"))
        reg = build_registry()
        self.assertEqual(tool_risk(reg["run_shell"], {"command": "git status"}, {}), RiskLevel.LOW)
        self.assertEqual(tool_risk(reg["run_shell"], {"command": "Remove-Item foo"}, {}), RiskLevel.HIGH)
        self.assertEqual(tool_risk(reg["delete_file"], {"path": "x.txt"}, {}), RiskLevel.HIGH)
        self.assertEqual(tool_risk(reg["submit_web_form"], {"url": "https://x"}, {}), RiskLevel.HIGH)
        self.assertEqual(tool_risk(reg["whatsapp_draft"], {"contact": "A", "message": "hi"}, {}), RiskLevel.HIGH)

    def test_agent_approval_gate_decline_and_finish(self) -> None:
        calls = {"n": 0, "asked": 0}

        def fake_llm(_msgs, _prov, _mdl):
            calls["n"] += 1
            if calls["n"] == 1:
                return json.dumps({
                    "thought": "Delete old log",
                    "action": "delete_file",
                    "args": {"path": "C:/nonexistent/old-log.txt"},
                    "step_title": "Delete file",
                })
            return json.dumps({"thought": "User declined", "action": "finish", "summary": "Stopped safely."})

        agent = AgentEngine(llm_fn=fake_llm)
        res = agent.run_goal(
            "Clean up file",
            context={},
            request_approval=lambda _t, _d, _tool, _a: (calls.__setitem__("asked", calls["asked"] + 1) or False),
        )
        self.assertEqual(calls["asked"], 1)
        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["steps"][0]["status"], "declined")

    def test_cron_matcher(self) -> None:
        dt = datetime(2026, 12, 29, 9, 30)
        self.assertTrue(cron_matches("30 9 * * *", dt))
        self.assertTrue(cron_matches("*/15 * * * *", dt))
        self.assertFalse(cron_matches("0 10 * * *", dt))

    def test_secrets_store_validation(self) -> None:
        with self.assertRaises(ValueError):
            secrets_store.set_api_key("unknown_provider", "abc")


class DocToolsAndBundleTests(unittest.TestCase):
    def test_doc_formats_and_zip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            txt = root / "note.md"
            doc_tools.write_document(str(txt), "# Hello MITRA", allowed_root=root, overwrite=True)
            self.assertIn("Hello MITRA", doc_tools.read_document(str(txt), allowed_root=root))

            jsn = root / "data.json"
            doc_tools.write_document(str(jsn), '{"ok": true}', allowed_root=root, overwrite=True)
            self.assertIn('"ok": true', doc_tools.read_document(str(jsn), allowed_root=root))

            csv_p = root / "table.csv"
            doc_tools.write_document(str(csv_p), '[{"a":1,"b":2}]', allowed_root=root, overwrite=True)
            self.assertIn("a | b", doc_tools.read_document(str(csv_p), allowed_root=root))

            pdf_p = root / "summary.pdf"
            doc_tools.write_document(str(pdf_p), "MITRA PDF Report\nLine 2", allowed_root=root, overwrite=True)
            self.assertTrue(pdf_p.exists() and pdf_p.read_bytes().startswith(b"%PDF-1.4"))

            docx_p = root / "report.docx"
            doc_tools.write_document(str(docx_p), "# Title\n- Bullet one", allowed_root=root, overwrite=True)
            self.assertIn("Bullet one", doc_tools.read_document(str(docx_p), allowed_root=root))

            zp = root / "archive.zip"
            doc_tools.create_zip_archive(str(txt), str(zp), allowed_root=root)
            out_dir = root / "extracted"
            doc_tools.extract_zip_archive(str(zp), str(out_dir), allowed_root=root)
            self.assertTrue((out_dir / "note.md").exists())

            with self.assertRaises(MitraProblem):
                doc_tools.read_document(str(root / ".env"), allowed_root=root)

    def test_bundled_html_has_no_es_module_markers(self) -> None:
        bundled = desktop_shell.build_bundled_html()
        self.assertIn("MITRA", bundled)
        self.assertNotIn('<script type="module"', bundled)
        self.assertNotIn('from "/crystal3d.js"', bundled)
        self.assertNotIn("export class MitraCrystalRenderer", bundled)

    def test_native_voice_engine_and_bridge(self) -> None:
        from backend.voice_engine import NativeVoiceEngine

        cmds: list[str] = []
        wakes: list[int] = []
        stops: list[int] = []
        ve = NativeVoiceEngine(
            on_command=lambda t: cmds.append(t),
            on_wake=lambda: wakes.append(1),
            on_stop=lambda: stops.append(1),
            on_state=lambda _s: None,
            on_level=lambda _l, _b=None: None,
        )
        # Wake phrase with inline command executes immediately
        ve._handle_transcript("Hey Mitra open notepad", is_command=False)
        self.assertEqual(len(wakes), 1)
        self.assertEqual(cmds, ["open notepad"])

        # Direct command mode submits transcript
        ve._handle_transcript("open whatsapp in chrome", is_command=True)
        self.assertEqual(cmds[-1], "open whatsapp in chrome")

        # Stop command triggers barge-in stop callback
        ve._handle_transcript("stop mitra", is_command=True)
        self.assertEqual(len(stops), 1)

        # Silence hallucination is ignored
        ve._handle_transcript("Thank you.", is_command=True)
        self.assertEqual(len(cmds), 2)

        # Verify all pywebview voice bridge methods exist
        for method in ("voice_start", "voice_stop", "voice_ptt_down", "voice_ptt_up", "voice_set_wake", "voice_status", "voice_list_devices", "voice_set_device"):
            self.assertTrue(hasattr(desktop_shell.MitraAPI, method), f"Missing MitraAPI.{method}")

        # Verify adaptive noise-floor calibration & quiet audio normalization
        import numpy as np
        from backend.voice_engine import normalize_audio_for_stt, NO_AUDIO_MESSAGE

        quiet = (np.sin(np.linspace(0, 100, 1600)) * 0.015).astype(np.float32)
        normed = normalize_audio_for_stt(quiet, np)
        self.assertGreater(float(np.max(np.abs(normed))), 0.60)
        self.assertLessEqual(float(np.max(np.abs(normed))), 0.99)
        quiet2 = (np.sin(np.linspace(0, 100, 1600)) * 0.025).astype(np.float32)
        self.assertGreater(float(np.max(np.abs(normalize_audio_for_stt(quiet2, np)))), 0.80)

        # Verify click-to-submit with silent buffer emits clear actionable notice
        ve.listening_command = True
        ve._turn_buf = [np.zeros(4000, dtype=np.float32)]
        ve._session_peak = 0.0
        snap = ve.stop_listening(submit_if_captured=True)
        self.assertEqual(snap["phase"], "error")
        self.assertEqual(snap["notice"], NO_AUDIO_MESSAGE)

        # Verify selectable device list always includes Auto option
        devs = ve.list_input_devices()
        self.assertGreaterEqual(len(devs), 1)
        self.assertEqual(devs[0]["id"], "auto")

        # Verify native voice.js bypasses browser getUserMedia & supports click-to-submit
        bundled = desktop_shell.build_bundled_html()
        self.assertIn("window.pywebview?.api?.voice_start", bundled)
        self.assertIn("voice_ptt_down", bundled)
        self.assertIn("voice_set_wake", bundled)
        self.assertIn("voice_stop(true)", bundled)
        self.assertIn("selMicDevice", bundled)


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
                auth_hdr = {"X-MITRA-Token": server.session_token}
                # Unauthenticated /api/* requests must be rejected with 401
                import urllib.error
                with self.assertRaises(urllib.error.HTTPError) as ctx_401:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=3)
                self.assertEqual(ctx_401.exception.code, 401)

                # /api/health stays accessible for local liveness probe
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=3) as r:
                    health = json.loads(r.read().decode())
                    self.assertTrue(health["ok"])
                    self.assertEqual(health["version"], "7.0-win")

                req_state = urllib.request.Request(f"http://127.0.0.1:{port}/api/state", headers=auth_hdr)
                with urllib.request.urlopen(req_state, timeout=3) as r:
                    state = json.loads(r.read().decode())
                    self.assertEqual(len(state["allStages"]), 11)
                    self.assertEqual(state["version"], "7.0")
                    self.assertIn("tasks", state)
                    self.assertIn("voiceEngine", state)
                    self.assertIn("apiKeys", state)
                    self.assertIn("memories", state)
                    self.assertIn("modelManager", state)

                req_vs = urllib.request.Request(f"http://127.0.0.1:{port}/api/voice/status", headers=auth_hdr)
                with urllib.request.urlopen(req_vs, timeout=3) as r:
                    vs = json.loads(r.read().decode())
                    self.assertIn("phase", vs)
                    self.assertIn("voiceState", vs)
                    self.assertIn("levels", vs)
                    self.assertEqual(len(vs["levels"]), 24)

                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3) as r:
                    html = r.read().decode()
                    self.assertIn("MITRA 7", html)
                    self.assertIn("mitra-session-token", html)

                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/command",
                    data=json.dumps({"text": "Explain Java"}).encode(),
                    headers={"Content-Type": "application/json", **auth_hdr},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3) as r:
                    self.assertTrue(json.loads(r.read().decode())["accepted"])
                st = {}
                for _ in range(25):
                    req_poll = urllib.request.Request(f"http://127.0.0.1:{port}/api/state", headers=auth_hdr)
                    with urllib.request.urlopen(req_poll, timeout=3) as r:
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
