"""MITRA 6 for Windows — Native Standalone Desktop Shell (pywebview + Edge WebView2).

- Zero exposed localhost HTTP server: loads web assets in-process via bundled HTML + JS bridge.
- System tray icon (pystray) with Open Cockpit / Toggle Mini Orb / Wake Listening / Pause Tasks / Quit.
- System-wide Win32 global hotkeys (RegisterHotKey via ctypes):
    * Ctrl+Alt+M  : Summon/focus MITRA & toggle voice listening
    * Ctrl+Shift+M: Toggle always-on-top Mini Orb mode
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any

# Support PyInstaller frozen bundle resource lookup
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    ROOT_DIR = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    APP_EXE = Path(sys.executable)
else:
    ROOT_DIR = Path(__file__).resolve().parent
    APP_EXE = ROOT_DIR / "start_mitra.bat"

WEB_DIR = ROOT_DIR / "web"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend import automation, secrets_store  # noqa: E402
from backend.assistant import Assistant  # noqa: E402
from backend.core import MitraProblem  # noqa: E402
from backend.store import Store  # noqa: E402

# Win32 Hotkey constants
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
VK_M = 0x4D
HK_SUMMON = 1
HK_MINI = 2


def build_bundled_html() -> str:
    """Bundle web/index.html + styles.css + JS modules into a single self-contained HTML doc.

    Avoids running any local HTTP server or hitting file:// ES-module CORS blocks inside WebView2.
    """
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
    crystal_js = (WEB_DIR / "crystal3d.js").read_text(encoding="utf-8")
    voice_js = (WEB_DIR / "voice.js").read_text(encoding="utf-8")
    app_js = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    # Convert ES module exports/imports into ordered classic scripts cleanly
    crystal_js = re.sub(r"^\s*export\s+(?=(?:const|let|var|class|function)\b)", "", crystal_js, flags=re.MULTILINE)
    voice_js = re.sub(r"^\s*export\s+(?=(?:const|let|var|class|function)\b)", "", voice_js, flags=re.MULTILINE)
    app_js = re.sub(r'^\s*import\s+\{[^}]+\}\s+from\s+["\']/[^"\']+["\'];?\s*$', "", app_js, flags=re.MULTILINE)

    html = html.replace('<link rel="stylesheet" href="/styles.css" />', f"<style>\n{css}\n</style>")
    combined = (
        f"<script>\n{crystal_js}\n</script>\n"
        f"<script>\n{voice_js}\n</script>\n"
        f"<script>\n{app_js}\n</script>"
    )
    html = html.replace('<script type="module" src="/app.js"></script>', combined)
    return html


def create_tray_icon_image():
    """Draw a crisp geometric MITRA crystal tray icon with Pillow."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (4, 7, 13, 255))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([2, 2, 61, 61], radius=14, fill=(9, 20, 38, 255), outline=(82, 229, 255, 220), width=2)
    d.polygon([(12, 48), (19, 14), (27, 30), (20, 49)], fill=(238, 246, 252, 255))
    d.polygon([(52, 48), (45, 14), (37, 30), (44, 49)], fill=(238, 246, 252, 255))
    d.polygon([(19, 14), (32, 36), (45, 14), (32, 52)], fill=(82, 229, 255, 255))
    return img


class MitraAPI:
    """Direct in-process Python-to-JS bridge exposed at window.pywebview.api.*."""

    def __init__(self, assistant: Assistant, shell: "DesktopShell") -> None:
        self._a = assistant
        self._shell = shell

    # Core state & commands
    def get_health(self) -> dict[str, Any]:
        return {"ok": True, "platform": "windows-native", "version": "7.0-native"}

    def get_state(self) -> dict[str, Any]:
        return self._a.snapshot()

    def get_telemetry(self) -> dict[str, Any]:
        return automation.telemetry_snapshot()

    def get_permissions(self) -> dict[str, Any]:
        return automation.permissions_snapshot()

    def get_apps(self) -> dict[str, Any]:
        return {"apps": automation.app_registry_snapshot()}

    def get_voices(self) -> dict[str, Any]:
        return {"voices": automation.list_sapi_voices()}

    def get_export(self) -> dict[str, Any]:
        return self._a.store.export_snapshot()

    def command(self, text: str, source: str = "typed") -> dict[str, Any]:
        return self._a.submit_command(str(text or ""), source=str(source or "typed"))

    def stop(self) -> dict[str, Any]:
        self._a.stop()
        return {"ok": True}

    def approve(self, approved: bool, edits: dict[str, Any] | None = None, approval_id: str | None = None) -> dict[str, Any]:
        ok = self._a.respond_approval(bool(approved), edits=edits or {}, approval_id=approval_id)
        return {"ok": ok}

    def emergency_stop(self) -> dict[str, Any]:
        self._a.stop()
        return {"ok": True}

    # MITRA 7 Semantic Memory, Feedback, Screen, Proactive, Model & Performance APIs
    def memory_search(self, query: str, category: str | None = None) -> dict[str, Any]:
        return {"results": self._a.memory.search(str(query), category=category or None)}

    def memory_add(self, content: str, category: str = "long_term_fact") -> dict[str, Any]:
        rec = self._a.memory.remember(str(content), category=str(category), source="user", confirmed=True)
        self._a._emit("state")
        return {"ok": True, "memory": rec}

    def memory_delete(self, memory_id: int) -> dict[str, Any]:
        ok = self._a.memory.delete(int(memory_id))
        self._a._emit("state")
        return {"ok": ok}

    def memory_reset(self, category: str | None = None) -> dict[str, Any]:
        count = self._a.memory.reset(category=category or None)
        self._a._emit("state")
        return {"ok": True, "deleted": count}

    def memory_export(self) -> dict[str, Any]:
        return self._a.memory.export()

    def feedback_approve(self, memory_id: int) -> dict[str, Any]:
        rec = self._a.feedback.approve_inference(int(memory_id))
        self._a._emit("state")
        return {"ok": True, "memory": rec}

    def feedback_dismiss(self, memory_id: int) -> dict[str, Any]:
        ok = self._a.feedback.dismiss_inference(int(memory_id))
        self._a._emit("state")
        return {"ok": ok}

    def model_status(self) -> dict[str, Any]:
        return self._a.models.snapshot()

    def model_unload(self, tag: str = "") -> dict[str, Any]:
        ok = self._a.models.unload_model(str(tag))
        self._a._emit("state")
        return {"ok": ok}

    def screen_status(self) -> dict[str, Any]:
        return self._a.screen.status()

    def screen_set_enabled(self, enabled: bool) -> dict[str, Any]:
        self._a.set_preference("screen_awareness", "1" if enabled else "0")
        return self._a.screen.status()

    def proactive_configure(self, options: dict[str, Any]) -> dict[str, Any]:
        st = self._a.proactive.configure(**(options or {}))
        self._a._emit("state")
        return st

    def set_resource_profile(self, profile: str) -> dict[str, Any]:
        self._a.set_preference("resource_profile", str(profile))
        return self._a.perf.config()

    def set_control_mode(self, mode: str) -> dict[str, Any]:
        m = str(mode or "operator").lower()
        if m not in ("assistant", "operator", "autonomous"):
            raise MitraProblem("Control mode must be assistant, operator, or autonomous.")
        self._a.set_preference("control_mode", m)
        return {"ok": True, "controlMode": self._a.control_mode}

    def set_execution_mode(self, mode: str) -> dict[str, Any]:
        m = str(mode or "background_first").lower()
        if m not in ("background_first", "background_only", "interactive"):
            raise MitraProblem("Execution mode must be background_first, background_only, or interactive.")
        self._a.set_preference("execution_mode", m)
        return {"ok": True, "executionMode": self._a.execution_mode}

    def conn_list(self) -> dict[str, Any]:
        return {"connections": self._a.connections.list_connections(), "contacts": self._a.connections.list_contacts(), "ops": self._a.connections.recent_operations(limit=25)}

    def conn_connect(self, app_id: str, account_label: str, secrets_dict: dict[str, str] | None = None, metadata: dict[str, str] | None = None) -> dict[str, Any]:
        rec = self._a.connections.connect(app_id, account_label, secrets_dict=secrets_dict, metadata=metadata)
        self._a._emit("state")
        return {"ok": True, "connection": rec}

    def conn_disconnect(self, app_id: str, revoke: bool = True) -> dict[str, Any]:
        rec = self._a.connections.disconnect(app_id, delete_credentials=bool(revoke))
        self._a._emit("state")
        return {"ok": True, "connection": rec}

    def conn_save_contact(self, app_id: str, display_name: str, address: str, note: str = "") -> dict[str, Any]:
        rec = self._a.connections.save_contact_mapping(app_id, display_name, address, note)
        self._a._emit("state")
        return {"ok": True, "contact": rec}

    def conn_delete_contact(self, contact_id: int) -> dict[str, Any]:
        ok = self._a.connections.delete_contact(int(contact_id))
        self._a._emit("state")
        return {"ok": ok}

    def bg_cancel(self, job_id: str) -> dict[str, Any]:
        ok = self._a.bg_executor.cancel(str(job_id))
        self._a._emit("state")
        return {"ok": ok}

    def clear(self) -> dict[str, Any]:
        self._a.clear_conversation()
        return {"ok": True}

    def select_file(self, path: str | None) -> dict[str, Any]:
        self._a.selected_file = path or None
        self._a._emit("state")
        return {"ok": True}

    def pick_folder(self) -> dict[str, Any]:
        chosen = automation.pick_folder_dialog()
        if chosen:
            self._a.set_preference("active_project", chosen)
        return {"path": chosen}

    def set_preference(self, key: str, value: str) -> dict[str, Any]:
        self._a.set_preference(str(key), str(value))
        return {"ok": True}

    # Memory CRUD
    def save_note(self, text: str, note_id: int | None = None) -> dict[str, Any]:
        self._a.store.save_note(str(text), int(note_id) if note_id is not None else None)
        self._a._emit("state")
        return {"ok": True}

    def delete_note(self, note_id: int) -> dict[str, Any]:
        self._a.store.forget_note(int(note_id))
        self._a._emit("state")
        return {"ok": True}

    def save_project(self, alias: str, path: str) -> dict[str, Any]:
        resolved = Store.resolve_safe_directory(str(path))
        if not resolved:
            raise MitraProblem("Directory does not exist inside your user folder.")
        self._a.store.save_project(str(alias).strip() or "main project", str(resolved))
        self._a._emit("state")
        return {"ok": True, "path": str(resolved)}

    def delete_project(self, project_id: int) -> dict[str, Any]:
        self._a.store.delete_project(int(project_id))
        self._a._emit("state")
        return {"ok": True}

    def save_alias(self, phrase: str, command: str) -> dict[str, Any]:
        self._a.store.save_alias(str(phrase), str(command))
        self._a._emit("state")
        return {"ok": True}

    def delete_alias(self, alias_id: int) -> dict[str, Any]:
        self._a.store.delete_alias(int(alias_id))
        self._a._emit("state")
        return {"ok": True}

    def clear_audit(self) -> dict[str, Any]:
        self._a.store.clear_audit()
        self._a._emit("state")
        return {"ok": True}

    def delete_reminder(self, reminder_id: int) -> dict[str, Any]:
        self._a.store.delete_reminder(int(reminder_id))
        self._a._emit("state")
        return {"ok": True}

    # Autonomous Task Queue API
    def enqueue_task(self, title: str, goal: str, schedule_cron: str = "") -> dict[str, Any]:
        task = self._a.task_runner.enqueue(str(title), str(goal), str(schedule_cron or ""))
        return {"ok": True, "task": task}

    def task_action(self, task_id: int, action: str) -> dict[str, Any]:
        tid = int(task_id)
        if action == "pause":
            self._a.task_runner.pause(tid)
        elif action == "resume":
            self._a.task_runner.resume(tid)
        elif action == "cancel":
            self._a.task_runner.cancel(tid)
        elif action == "retry":
            self._a.task_runner.retry(tid)
        elif action == "delete":
            self._a.store.delete_task(tid)
            self._a._emit("state")
        return {"ok": True}

    # Secure Cloud API Key storage (Windows Credential Manager)
    def set_api_key(self, provider: str, api_key: str) -> dict[str, Any]:
        saved = secrets_store.set_api_key(str(provider), str(api_key))
        self._a._emit("state")
        return {"ok": True, "saved": saved, "status": secrets_store.status_snapshot()}

    # Native Voice Engine controls (direct Python bridge — zero browser mic API dependency)
    def voice_start(self) -> dict[str, Any]:
        return self._a.voice_engine.start_listening()

    def voice_stop(self, submit: bool = False) -> dict[str, Any]:
        return self._a.voice_engine.stop_listening(submit_if_captured=bool(submit))

    def voice_list_devices(self) -> dict[str, Any]:
        return {
            "devices": self._a.voice_engine.list_input_devices(),
            "selected": self._a.voice_engine.preferred_device,
        }

    def voice_set_device(self, device_id: str) -> dict[str, Any]:
        val = str(device_id or "auto")
        self._a.set_preference("mic_device", val)
        return self._a.voice_engine.snapshot()

    def voice_ptt_down(self) -> dict[str, Any]:
        return self._a.voice_engine.start_ptt()

    def voice_ptt_up(self) -> dict[str, Any]:
        return self._a.voice_engine.stop_ptt()

    def voice_set_wake(self, enabled: bool) -> dict[str, Any]:
        return self._a.voice_engine.set_wake_enabled(bool(enabled))

    def voice_status(self) -> dict[str, Any]:
        return self._a.voice_engine.snapshot()

    def toggle_native_voice(self, enable: bool) -> dict[str, Any]:
        return self._a.voice_engine.set_wake_enabled(bool(enable))

    def set_voice_option(self, key: str, value: str) -> dict[str, Any]:
        return self._a.voice_engine.set_option(str(key), value)

    def speak(self, text: str, voice: str = "", rate: int = 0) -> dict[str, Any]:
        self._a.voice_engine.speak(str(text), str(voice))
        return {"ok": True}

    def refresh_ollama(self) -> dict[str, Any]:
        self._a._refresh_ollama_async()
        return {"ok": True}

    def set_startup(self, enabled: bool) -> dict[str, Any]:
        ok = automation.set_startup_enabled(bool(enabled), APP_EXE)
        return {"enabled": ok}

    # Native Frameless Window Controls
    def win_minimize(self) -> None:
        self._shell.minimize_window()

    def win_toggle_maximize(self) -> None:
        self._shell.toggle_maximize()

    def win_hide_to_tray(self) -> None:
        self._shell.hide_window()

    def win_set_mini_mode(self, mini: bool) -> None:
        self._shell.set_mini_mode(bool(mini))


class DesktopShell:
    def __init__(self, start_mini: bool = False) -> None:
        self.assistant = Assistant(launcher_bat=APP_EXE)
        self.api = MitraAPI(self.assistant, self)
        self.window: Any = None
        self.tray: Any = None
        self._is_mini = start_mini
        self._is_max = False
        self._quitting = False
        self._hotkey_thread_id: int | None = None
        self._last_level_push = 0.0

        self.assistant.subscribe(self._on_assistant_event)

    def _push_js(self, payload: dict[str, Any]) -> None:
        if not self.window or self._quitting:
            return
        try:
            encoded = json.dumps(payload, ensure_ascii=False)
            self.window.evaluate_js(f"window.__mitraNativeEvent && window.__mitraNativeEvent({encoded});")
        except Exception:
            pass

    def _on_assistant_event(self, payload: dict[str, Any]) -> None:
        ev_type = payload.get("type")
        if ev_type == "voice_level":
            now = time.time()
            if now - self._last_level_push < 0.05:
                return
            self._last_level_push = now
            self._push_js({
                "type": "voice_level",
                "level": payload.get("level", 0),
                "levels": payload.get("levels", []),
                "rawRms": payload.get("rawRms", 0),
                "peak": payload.get("peak", 0),
            })
            return
        if ev_type == "speak":
            # Always speak via native TTS engine inside desktop shell so mic pauses for echo suppression
            self.assistant.voice_engine.speak(str(payload.get("text", "")))
            return
        self._push_js(payload)

    def show_window(self) -> None:
        if not self.window:
            return
        try:
            self.window.show()
            self.window.restore()
        except Exception:
            pass

    def hide_window(self) -> None:
        if not self.window:
            return
        try:
            self.window.hide()
        except Exception:
            pass

    def minimize_window(self) -> None:
        if self.window:
            try:
                self.window.minimize()
            except Exception:
                pass

    def toggle_maximize(self) -> None:
        if not self.window:
            return
        try:
            if self._is_max:
                self.window.restore()
                self._is_max = False
            else:
                self.window.maximize()
                self._is_max = True
        except Exception:
            pass

    def set_mini_mode(self, mini: bool) -> None:
        self._is_mini = mini
        if not self.window:
            return
        try:
            if mini:
                self.window.on_top = True
                self.window.resize(410, 420)
            else:
                self.window.on_top = False
                self.window.resize(1380, 840)
            self._push_js({"type": "set_mini", "mini": mini})
        except Exception:
            pass

    def toggle_mini(self) -> None:
        self.show_window()
        self.set_mini_mode(not self._is_mini)

    def summon_and_listen(self) -> None:
        self.show_window()
        self.assistant.voice_engine.start_listening()

    def quit_app(self) -> None:
        self._quitting = True
        if self._hotkey_thread_id and os.name == "nt":
            try:
                ctypes.windll.user32.PostThreadMessageW(self._hotkey_thread_id, 0x0012, 0, 0)  # WM_QUIT
            except Exception:
                pass
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.assistant.shutdown()
        if self.window:
            try:
                self.window.destroy()
            except Exception:
                pass

    def _start_hotkeys(self) -> None:
        if os.name != "nt":
            return

        def hk_loop() -> None:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            self._hotkey_thread_id = kernel32.GetCurrentThreadId()
            user32.RegisterHotKey(None, HK_SUMMON, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_M)
            user32.RegisterHotKey(None, HK_MINI, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_M)
            msg = wintypes.MSG()
            try:
                while not self._quitting and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    if msg.message == WM_HOTKEY:
                        if msg.wParam == HK_SUMMON:
                            self.summon_and_listen()
                        elif msg.wParam == HK_MINI:
                            self.toggle_mini()
            finally:
                user32.UnregisterHotKey(None, HK_SUMMON)
                user32.UnregisterHotKey(None, HK_MINI)

        threading.Thread(target=hk_loop, daemon=True).start()

    def _start_tray(self) -> None:
        def tray_loop() -> None:
            try:
                import pystray

                menu = pystray.Menu(
                    pystray.MenuItem("Open MITRA Cockpit", lambda _i, _m: (self.show_window(), self.set_mini_mode(False)), default=True),
                    pystray.MenuItem("Toggle Mini Orb", lambda _i, _m: self.toggle_mini()),
                    pystray.MenuItem(
                        "Toggle Wake Listening",
                        lambda _i, _m: self.assistant.voice_engine.set_wake_enabled(not self.assistant.voice_engine.wake_enabled),
                    ),
                    pystray.MenuItem(
                        "Mute Microphone",
                        lambda _i, _m: self.assistant.voice_engine.set_wake_enabled(False),
                    ),
                    pystray.MenuItem("Pause Active Tasks", lambda _i, _m: self.assistant.task_runner.pause_all()),
                    pystray.MenuItem("Emergency Stop", lambda _i, _m: self.assistant.stop()),
                    pystray.Menu.SEPARATOR,
                    pystray.MenuItem("Quit MITRA 7", lambda _i, _m: self.quit_app()),
                )
                self.tray = pystray.Icon("MITRA7", create_tray_icon_image(), "MITRA 7", menu)
                self.tray.run()
            except Exception:
                pass

        threading.Thread(target=tray_loop, daemon=True).start()

    def run(self) -> None:
        import webview

        html = build_bundled_html()
        w, h = (410, 420) if self._is_mini else (1380, 840)
        self.window = webview.create_window(
            title="MITRA 7",
            html=html,
            js_api=self.api,
            width=w,
            height=h,
            min_size=(360, 340) if self._is_mini else (820, 560),
            frameless=True,
            easy_drag=False,
            on_top=self._is_mini,
            background_color="#04070D",
        )

        def on_closing() -> bool:
            if not self._quitting:
                self.hide_window()
                return False  # close-to-tray
            return True

        self.window.events.closing += on_closing
        self._start_hotkeys()
        self._start_tray()
        try:
            webview.start(gui="edgechromium", debug=False)
        finally:
            self._quitting = True
            self.assistant.shutdown()


def main() -> None:
    start_mini = "--mini" in sys.argv
    shell = DesktopShell(start_mini=start_mini)
    shell.run()


if __name__ == "__main__":
    main()
