"""MITRA 7 ComputerController, 3 Control Modes & Section-30 Acceptance Command tests."""
from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import computer_controller  # noqa: E402
from backend.assistant import Assistant  # noqa: E402
from backend.contracts import PermissionLevel, VoiceState  # noqa: E402
from backend.core import MitraProblem  # noqa: E402
from backend.intent_engine import parse_intents  # noqa: E402
from backend.security_engine import evaluate_tool_permission  # noqa: E402
from backend.store import Store  # noqa: E402


class ComputerControllerTests(unittest.TestCase):
    def test_display_network_and_running_apps(self) -> None:
        disp = computer_controller.get_display_info()
        self.assertGreaterEqual(disp["monitors"], 1)
        net = computer_controller.network_status()
        self.assertIn("connected", net)
        apps = computer_controller.get_running_apps(5)
        self.assertIsInstance(apps, list)

    def test_large_files_and_duplicate_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a = root / "dup1.txt"
            b = root / "dup2.txt"
            c = root / "unique.txt"
            a.write_text("identical-payload-12345", encoding="utf-8")
            b.write_text("identical-payload-12345", encoding="utf-8")
            c.write_text("different-content", encoding="utf-8")

            dups = computer_controller.find_duplicate_candidates(root)
            self.assertEqual(len(dups), 1)
            self.assertEqual(len(dups[0]["files"]), 2)

            big = computer_controller.find_large_files(root, min_mb=0.00001)
            self.assertGreaterEqual(len(big), 2)

    def test_mouse_failsafe_and_tool_permissions(self) -> None:
        pg = computer_controller._load_pyautogui()
        self.assertTrue(pg.FAILSAFE)
        self.assertEqual(evaluate_tool_permission("power_action", {"action": "restart"}, {})[0], PermissionLevel.EXPLICIT_CONFIRMATION)
        self.assertEqual(evaluate_tool_permission("mouse_action", {"action": "click", "x": 10, "y": 10}, {})[0], PermissionLevel.EXPLICIT_CONFIRMATION)
        self.assertEqual(evaluate_tool_permission("keyboard_type", {"text": "hi"}, {})[0], PermissionLevel.EXPLICIT_CONFIRMATION)
        self.assertEqual(evaluate_tool_permission("network_status", {}, {})[0], PermissionLevel.READ_ONLY)
        self.assertEqual(evaluate_tool_permission("running_apps", {}, {})[0], PermissionLevel.READ_ONLY)
        self.assertEqual(VoiceState.PAUSED.value, "PAUSED")

        with self.assertRaises(MitraProblem):
            computer_controller.power_action("self_destruct")

    def test_unicode_typing_uses_clipboard_without_leaking(self) -> None:
        copied: list[str] = []

        class FakePG:
            FAILSAFE = True
            def hotkey(self, *_a): pass
            def press(self, *_a): pass
            def write(self, *_a, **_k): raise AssertionError("ASCII write should not be called for Telugu")

        with patch("backend.computer_controller._load_pyautogui", return_value=FakePG()), patch(
            "pyperclip.paste", return_value="original"
        ), patch("pyperclip.copy", side_effect=copied.append):
            msg = computer_controller.type_text_unicode("నమస్కారం MITRA")
        self.assertNotIn("నమస్కారం", msg)  # Never leaks typed text into logs
        self.assertEqual(copied[-1], "original")  # Restores prior clipboard


class ControlModeAndAcceptanceTests(unittest.TestCase):
    def test_assistant_mode_suggests_without_executing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            st = Store(Path(td))
            asst = Assistant(store=st)
            asst.proactive.stop()
            try:
                asst.set_preference("control_mode", "assistant")
                with patch("backend.automation.launch_app") as mock_launch:
                    asst.submit_command("Open Chrome")
                    for _ in range(40):
                        if not asst.running and len(asst.turns) >= 2:
                            break
                        time.sleep(0.05)
                    mock_launch.assert_not_called()
                    self.assertTrue(any(t.get("badge") == "SUGGESTED" for t in asst.turns))
            finally:
                asst.shutdown()

    def test_section30_acceptance_commands_parse_and_read_live_system(self) -> None:
        cases = [
            ("Hey Mitra.", "wakeGreeting"),
            ("Open Chrome.", "openApp"),
            ("Mitra, Chrome open cheyyi.", "openApp"),
            ("నా laptop battery percentage ఎంత?", "systemStatus"),
            ("Increase my volume.", "volume"),
            ("Open the Downloads folder.", "openFolder"),
            ("Explain what is currently on my screen.", "explainScreen"),
            ("Explain this error in Telugu.", "explainScreen"),
            ("Remember that I prefer Telugu explanations.", "saveMemory"),
            ("Create a Python project and open it in VS Code.", "assignTask"),
            ("Show my CPU and RAM usage.", "systemStatus"),
            ("Find PDF files in Downloads.", "searchFiles"),
            ("Mitra stop.", "stop"),
        ]
        for phrase, expected in cases:
            _, ints = parse_intents(phrase)
            self.assertEqual(ints[0].kind, expected, f"'{phrase}' parsed as {ints[0].kind} instead of {expected}")

        # Verify live read-only battery/CPU/RAM command runs cleanly inside Assistant
        with tempfile.TemporaryDirectory() as td:
            st = Store(Path(td))
            asst = Assistant(store=st)
            asst.proactive.stop()
            try:
                asst.submit_command("Show my CPU and RAM usage.")
                for _ in range(120):
                    if not asst.running and len(asst.turns) >= 2:
                        break
                    time.sleep(0.05)
                last = asst.turns[-1]
                self.assertEqual(last["badge"], "VERIFIED")
                self.assertIn("RAM:", last["text"])
                self.assertIn("Battery:", last["text"])
            finally:
                asst.shutdown()

    def test_create_folder_compound_safety(self) -> None:
        _, ints = parse_intents("Create a folder named AI Projects")
        self.assertEqual(ints[0].kind, "createFolder")
        self.assertEqual(ints[0].data["name"], "AI Projects")

        _, p_lock = parse_intents("Lock my computer")
        self.assertEqual(p_lock[0].kind, "lockComputer")

        _, p_rst = parse_intents("Restart my laptop")
        self.assertEqual(p_rst[0].kind, "powerAction")
        self.assertEqual(p_rst[0].data["action"], "restart")


if __name__ == "__main__":
    unittest.main()
