"""MITRA 6 for Windows — Local HTTP + SSE server (127.0.0.1 only)."""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import queue
import socket
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parent
WEB_DIR = ROOT_DIR / "web"

from backend import automation  # noqa: E402
from backend.assistant import Assistant  # noqa: E402
from backend.core import MitraProblem  # noqa: E402
from backend.store import Store  # noqa: E402

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")


def _find_free_port(preferred: int = 8765) -> int:
    for port in (preferred, 8766, 8767, 8768, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    return 8765


class MitraServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, addr: tuple[str, int], assistant: Assistant):
        super().__init__(addr, MitraHandler)
        self.assistant = assistant


class MitraHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # silence per-request spam
        return

    def _check_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        parsed = urlparse(origin)
        return parsed.hostname in ("127.0.0.1", "localhost")

    def _send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        if length > 2_000_000:
            raise MitraProblem("Payload too large.")
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw) if raw.strip() else {}

    def _serve_static(self, rel_path: str) -> None:
        if not rel_path or rel_path == "/":
            rel_path = "/index.html"
        target = (WEB_DIR / rel_path.lstrip("/")).resolve()
        try:
            target.relative_to(WEB_DIR.resolve())
        except ValueError:
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        data = target.read_bytes()
        ctype, _ = mimetypes.guess_type(str(target))
        self.send_response(200)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}" + ("; charset=utf-8" if (ctype or "").startswith(("text/", "application/javascript")) else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if not self._check_origin():
            self._send_json({"error": "Cross-origin access denied"}, 403)
            return
        path = urlparse(self.path).path
        a: Assistant = self.server.assistant  # type: ignore[attr-defined]

        if path == "/api/health":
            self._send_json({"ok": True, "platform": "windows", "version": "6.0-win"})
            return
        if path == "/api/state":
            self._send_json(a.snapshot())
            return
        if path == "/api/telemetry":
            self._send_json(automation.telemetry_snapshot())
            return
        if path == "/api/permissions":
            self._send_json(automation.permissions_snapshot())
            return
        if path == "/api/apps":
            self._send_json({"apps": automation.app_registry_snapshot()})
            return
        if path == "/api/voices":
            self._send_json({"voices": automation.list_sapi_voices()})
            return
        if path == "/api/voice/status":
            self._send_json(a.voice_engine.snapshot())
            return
        if path == "/api/voice/devices":
            self._send_json({"devices": a.voice_engine.list_input_devices(), "selected": a.voice_engine.preferred_device})
            return
        if path == "/api/export":
            self._send_json(a.store.export_snapshot())
            return
        if path == "/api/events":
            self._handle_sse(a)
            return
        self._serve_static(path)

    def _handle_sse(self, a: Assistant) -> None:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=32)

        def on_event(payload: dict[str, Any]) -> None:
            try:
                q.put_nowait(payload)
            except queue.Full:
                pass

        a.subscribe(on_event)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            init_msg = f"data: {json.dumps({'type': 'state', 'state': a.snapshot()}, ensure_ascii=False)}\n\n"
            self.wfile.write(init_msg.encode("utf-8"))
            self.wfile.flush()
            while True:
                try:
                    ev = q.get(timeout=15)
                    chunk = f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode("utf-8")
                except queue.Empty:
                    chunk = b": keepalive\n\n"
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            a.unsubscribe(on_event)

    def do_POST(self) -> None:
        if not self._check_origin():
            self._send_json({"error": "Cross-origin access denied"}, 403)
            return
        path = urlparse(self.path).path
        a: Assistant = self.server.assistant  # type: ignore[attr-defined]
        try:
            body = self._read_json()

            if path == "/api/command":
                res = a.submit_command(str(body.get("text", "")), source=str(body.get("source", "typed")))
                self._send_json(res)
                return
            if path == "/api/stop":
                a.stop()
                self._send_json({"ok": True})
                return
            if path == "/api/approve":
                a.respond_approval(bool(body.get("approved", False)), edits=body.get("edits") or {})
                self._send_json({"ok": True})
                return
            if path == "/api/clear":
                a.clear_conversation()
                self._send_json({"ok": True})
                return
            if path == "/api/select-file":
                a.selected_file = body.get("path") or None
                a._emit("state")
                self._send_json({"ok": True})
                return
            if path == "/api/pick-folder":
                chosen = automation.pick_folder_dialog()
                if chosen:
                    a.set_preference("active_project", chosen)
                self._send_json({"path": chosen})
                return
            if path == "/api/preference":
                a.set_preference(str(body.get("key", "")), str(body.get("value", "")))
                self._send_json({"ok": True})
                return
            if path == "/api/notes":
                note_id = body.get("id")
                a.store.save_note(str(body.get("text", "")), int(note_id) if note_id is not None else None)
                a._emit("state")
                self._send_json({"ok": True})
                return
            if path == "/api/notes/delete":
                a.store.forget_note(int(body["id"]))
                a._emit("state")
                self._send_json({"ok": True})
                return
            if path == "/api/projects":
                resolved = Store.resolve_safe_directory(str(body.get("path", "")))
                if not resolved:
                    raise MitraProblem("Directory does not exist inside your user folder.")
                alias = str(body.get("alias", "")).strip() or "main project"
                a.store.save_project(alias, str(resolved))
                a._emit("state")
                self._send_json({"ok": True, "path": str(resolved)})
                return
            if path == "/api/projects/delete":
                a.store.delete_project(int(body["id"]))
                a._emit("state")
                self._send_json({"ok": True})
                return
            if path == "/api/aliases":
                a.store.save_alias(str(body.get("phrase", "")), str(body.get("command", "")))
                a._emit("state")
                self._send_json({"ok": True})
                return
            if path == "/api/aliases/delete":
                a.store.delete_alias(int(body["id"]))
                a._emit("state")
                self._send_json({"ok": True})
                return
            if path == "/api/audit/clear":
                a.store.clear_audit()
                a._emit("state")
                self._send_json({"ok": True})
                return
            if path == "/api/reminders/delete":
                a.store.delete_reminder(int(body["id"]))
                a._emit("state")
                self._send_json({"ok": True})
                return
            if path == "/api/startup":
                enabled = bool(body.get("enabled", False))
                bat = a.launcher_bat or (ROOT_DIR / "start_mitra.bat")
                ok = automation.set_startup_enabled(enabled, bat)
                self._send_json({"enabled": ok})
                return
            if path == "/api/speak":
                automation.speak_sapi(str(body.get("text", "")), str(body.get("voice", "")), int(body.get("rate", 0)))
                self._send_json({"ok": True})
                return
            if path == "/api/ollama/refresh":
                a._refresh_ollama_async()
                self._send_json({"ok": True})
                return
            if path == "/api/tasks":
                task = a.task_runner.enqueue(str(body.get("title", "")), str(body.get("goal", "")), str(body.get("scheduleCron", "")))
                self._send_json({"ok": True, "task": task})
                return
            if path == "/api/tasks/action":
                tid = int(body["id"])
                act = str(body.get("action", ""))
                if act == "pause":
                    a.task_runner.pause(tid)
                elif act == "resume" or act == "retry":
                    a.task_runner.resume(tid)
                elif act == "cancel":
                    a.task_runner.cancel(tid)
                elif act == "delete":
                    a.store.delete_task(tid)
                    a._emit("state")
                self._send_json({"ok": True})
                return
            if path == "/api/secrets":
                from backend import secrets_store

                saved = secrets_store.set_api_key(str(body.get("provider", "")), str(body.get("apiKey", "")))
                a._emit("state")
                self._send_json({"ok": True, "saved": saved, "status": secrets_store.status_snapshot()})
                return
            if path == "/api/voice/start":
                self._send_json(a.voice_engine.start_listening())
                return
            if path == "/api/voice/stop":
                self._send_json(a.voice_engine.stop_listening(submit_if_captured=bool(body.get("submit", False))))
                return
            if path == "/api/voice/device":
                val = str(body.get("deviceId", "auto"))
                a.set_preference("mic_device", val)
                self._send_json(a.voice_engine.snapshot())
                return
            if path == "/api/voice/ptt-down":
                self._send_json(a.voice_engine.start_ptt())
                return
            if path == "/api/voice/ptt-up":
                self._send_json(a.voice_engine.stop_ptt())
                return
            if path == "/api/voice/wake":
                self._send_json(a.voice_engine.set_wake_enabled(bool(body.get("enabled", False))))
                return
            if path == "/api/native-voice/toggle":
                self._send_json(a.voice_engine.set_wake_enabled(bool(body.get("enabled", False))))
                return
            if path == "/api/native-voice/option":
                ve = a.voice_engine
                k = str(body.get("key", ""))
                v = str(body.get("value", ""))
                if k == "model_size" and v in ("auto", "tiny", "base", "base.en", "small", "small.en", "large-v3-turbo"):
                    ve.model_size = v
                    ve._whisper_model = None
                elif k == "language":
                    ve.language = v
                elif k == "tts_backend" and v in ("sapi", "edge"):
                    ve.tts_backend = v
                elif k == "spoken":
                    ve.spoken = str(v) in ("1", "true", "True")
                self._send_json(ve.snapshot())
                return
            self._send_json({"error": "Not found"}, 404)
        except MitraProblem as exc:
            self._send_json({"error": exc.message}, 400)
        except Exception as exc:
            self._send_json({"error": str(exc)}, 500)


def main() -> None:
    parser = argparse.ArgumentParser(description="MITRA 6 Windows local server")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open-browser", action="store_true")
    parser.add_argument("--mini", action="store_true")
    args = parser.parse_args()

    port = _find_free_port(args.port)
    assistant = Assistant(launcher_bat=ROOT_DIR / "start_mitra.bat")
    server = MitraServer(("127.0.0.1", port), assistant)
    url = f"http://127.0.0.1:{port}/" + ("?mode=mini" if args.mini else "")
    print(f"MITRA 6 (Windows) running at {url}", flush=True)
    if args.open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        assistant.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
