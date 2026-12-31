"""System controls: brightness, media playback, clipboard, allowlisted shell, and vision."""
from __future__ import annotations

import base64
import ctypes
import json
import os
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

from .. import automation, ollama_client, secrets_store
from ..contracts import PermissionLevel
from ..core import MitraProblem
from ..security_engine import redact_secrets, validate_command, wrap_untrusted_content

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def is_allowlisted_command(command: str) -> bool:
    lvl, _reason, _argv = validate_command(command)
    return lvl == PermissionLevel.READ_ONLY


def run_shell_command(command: str, timeout: int = 25, cwd: str | None = None) -> str:
    """Execute a validated terminal command (no shell=True, no ExecutionPolicy Bypass)."""
    cmd = (command or "").strip()
    if not cmd:
        raise MitraProblem("Empty command.")
    lvl, reason, argv = validate_command(cmd)
    if lvl == PermissionLevel.BLOCKED:
        raise MitraProblem(f"Blocked command: {reason}")
    if lvl == PermissionLevel.READ_ONLY and argv:
        # Execute allowlisted native binary directly without spawning PowerShell Bypass
        exe_low = Path(argv[0]).name.lower()
        if exe_low in ("git", "git.exe", "python", "python.exe", "python3", "node", "node.exe", "npm", "npm.cmd", "whoami", "whoami.exe", "hostname", "hostname.exe", "ipconfig", "ipconfig.exe", "systeminfo", "systeminfo.exe"):
            res = subprocess.run(
                argv,
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=_NO_WINDOW,
            )
            out = redact_secrets(((res.stdout or "") + (res.stderr or "")).strip()[:8000])
            if res.returncode != 0:
                raise MitraProblem(f"Exit {res.returncode}\n{out}")
            return out or "Exit 0 (no output)"
    # Non-allowlisted commands reach here ONLY after explicit user approval in SafeActionExecutor
    res = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=_NO_WINDOW,
    )
    out = redact_secrets(((res.stdout or "") + (res.stderr or "")).strip()[:8000])
    if res.returncode != 0:
        raise MitraProblem(f"Exit {res.returncode}\n{out}")
    return out or "Exit 0 (no output)"


def show_desktop() -> str:
    """Toggle Windows Show Desktop safely via Win+D."""
    if os.name != "nt":
        raise MitraProblem("Show Desktop requires Windows.")
    u = ctypes.windll.user32
    VK_LWIN = 0x5B
    VK_D = 0x44
    KEYEVENTF_KEYUP = 0x0002
    try:
        u.keybd_event(VK_LWIN, 0, 0, 0)
        u.keybd_event(VK_D, 0, 0, 0)
    finally:
        u.keybd_event(VK_D, 0, KEYEVENTF_KEYUP, 0)
        u.keybd_event(VK_LWIN, 0, KEYEVENTF_KEYUP, 0)
    return "Toggled Windows Desktop."


def set_brightness(level_percent: int) -> str:
    if os.name != "nt":
        raise MitraProblem("Brightness control requires Windows.")
    pct = max(0, min(100, int(level_percent)))
    ps = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {pct})"
    res = automation._run_ps(ps, timeout=10)
    if res.returncode != 0:
        raise MitraProblem("Monitor brightness control unavailable on this display (common on external desktops).")
    return f"Screen brightness set to {pct}%."


def media_control(action: str) -> str:
    """Media playback keys via Win32 keybd_event."""
    if os.name != "nt":
        raise MitraProblem("Media control requires Windows.")
    vk_map = {
        "play": 0xB3,
        "pause": 0xB3,
        "play_pause": 0xB3,
        "toggle": 0xB3,
        "next": 0xB0,
        "prev": 0xB1,
        "previous": 0xB1,
        "stop": 0xB2,
    }
    vk = vk_map.get((action or "").strip().lower())
    if not vk:
        raise MitraProblem(f"Unknown media action: {action}")
    u = ctypes.windll.user32
    u.keybd_event(vk, 0, 0, 0)
    u.keybd_event(vk, 0, 2, 0)
    return f"Sent media key: {action}."


def clipboard_read() -> str:
    if os.name != "nt":
        return ""
    res = automation._run_ps("Get-Clipboard -Raw", timeout=5)
    return (res.stdout or "").strip()[:8000] if res.returncode == 0 else ""


def clipboard_write(text: str) -> str:
    automation.copy_to_clipboard(str(text or ""))
    return f"Copied {len(str(text or ''))} character(s) to clipboard."


def inspect_screen_vision(question: str = "Describe what is visible on screen and note any errors.", provider: str = "ollama", model: str = "") -> str:
    """Combine local WinRT OCR with optional multimodal vision inspection (Ollama moondream / Gemini)."""
    ocr_text = ""
    try:
        ocr_text = automation.read_screen_ocr()
    except Exception as exc:
        ocr_text = f"(OCR unavailable: {exc})"

    # Capture temporary screenshot for vision model if available
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tmp_png = Path(tf.name)
    try:
        try:
            from PIL import ImageGrab

            img = ImageGrab.grab(all_screens=False)
            img.thumbnail((1280, 720))
            img.save(str(tmp_png), "PNG")
        except Exception:
            return f"Screen OCR:\n{ocr_text[:2000]}"

        b64 = base64.b64encode(tmp_png.read_bytes()).decode("ascii")

        if provider == "gemini":
            key = secrets_store.get_api_key("gemini")
            if key:
                g_model = model or "gemini-2.0-flash"
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{g_model}:generateContent?key={key}"
                payload = json.dumps({
                    "contents": [{"parts": [
                        {"text": question},
                        {"inline_data": {"mime_type": "image/png", "data": b64}},
                    ]}]
                }).encode("utf-8")
                req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    txt = data["candidates"][0]["content"]["parts"][0]["text"]
                    return f"Vision ({g_model}):\n{txt}\n\nOCR excerpt:\n{ocr_text[:800]}"

        # Try local Ollama vision model (e.g. moondream)
        info = ollama_client.list_models()
        if info.get("available"):
            vis_model = model if ("moondream" in model or "llava" in model or "vision" in model) else next(
                (m for m in info["models"] if any(k in m.lower() for k in ("moondream", "llava", "vision", "qwen2.5vl"))),
                None,
            )
            if vis_model:
                payload = json.dumps({
                    "model": vis_model,
                    "stream": False,
                    "prompt": question,
                    "images": [b64],
                }).encode("utf-8")
                req = urllib.request.Request(
                    f"{ollama_client.OLLAMA_BASE}/api/generate",
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=45) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    txt = (data.get("response") or "").strip()
                    if txt:
                        return f"Vision ({vis_model}):\n{txt}\n\nOCR excerpt:\n{ocr_text[:800]}"

        return wrap_untrusted_content("screen_ocr", ocr_text, max_chars=2400)
    finally:
        tmp_png.unlink(missing_ok=True)
