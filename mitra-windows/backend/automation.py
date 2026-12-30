"""Windows desktop automation: apps, windows, folders, files, checks, volume, OCR, screenshot, telemetry."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .core import MitraProblem, clean, matches, words
from .intent_engine import canonical_app_name, valid_app_name

# Curated Windows app registry (safe known targets, zero arbitrary shell paths)
WINDOWS_APPS: dict[str, dict[str, Any]] = {
    "Microsoft Edge": {
        "paths": [
            r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
            r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
        ],
        "process": ["msedge.exe"],
        "standard": True,
    },
    "Google Chrome": {
        "paths": [
            r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
            r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
            r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
        ],
        "process": ["chrome.exe"],
        "standard": True,
    },
    "Brave Browser": {
        "paths": [
            r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe",
        ],
        "process": ["brave.exe"],
        "standard": True,
    },
    "Mozilla Firefox": {
        "paths": [
            r"%ProgramFiles%\Mozilla Firefox\firefox.exe",
            r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe",
            r"%LOCALAPPDATA%\Mozilla Firefox\firefox.exe",
        ],
        "which": "firefox.exe",
        "process": ["firefox.exe"],
        "standard": True,
    },
    "Opera": {
        "paths": [
            r"%LOCALAPPDATA%\Programs\Opera\launcher.exe",
            r"%LOCALAPPDATA%\Programs\Opera\opera.exe",
            r"%ProgramFiles%\Opera\launcher.exe",
        ],
        "process": ["opera.exe", "launcher.exe"],
        "standard": True,
    },
    "Antigravity": {
        "paths": [
            r"%LOCALAPPDATA%\Programs\Antigravity\Antigravity.exe",
            r"%ProgramFiles%\Antigravity\Antigravity.exe",
        ],
        "which": "antigravity",
        "process": ["antigravity.exe"],
        "standard": True,
    },
    "WhatsApp": {
        "uwp_match": "whatsapp",
        "uri": "whatsapp://",
        "web_fallback": "https://web.whatsapp.com",
        "process": ["whatsapp.exe", "whatsapp.root.exe"],
        "standard": True,
    },
    "VS Code": {
        "paths": [
            r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe",
            r"%ProgramFiles%\Microsoft VS Code\Code.exe",
        ],
        "which": "code",
        "process": ["code.exe"],
        "standard": True,
    },
    "File Explorer": {
        "which": "explorer.exe",
        "paths": [r"%SystemRoot%\explorer.exe"],
        "process": ["explorer.exe"],
        "standard": True,
    },
    "Windows Terminal": {
        "which": "wt.exe",
        "uwp_match": "microsoft.windowsterminal",
        "process": ["windowsterminal.exe"],
        "standard": True,
    },
    "PowerShell": {
        "which": "powershell.exe",
        "paths": [r"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"],
        "process": ["powershell.exe"],
        "standard": True,
    },
    "Command Prompt": {
        "which": "cmd.exe",
        "paths": [r"%SystemRoot%\System32\cmd.exe"],
        "process": ["cmd.exe"],
        "standard": True,
    },
    "Cursor": {
        "paths": [r"%LOCALAPPDATA%\Programs\cursor\Cursor.exe"],
        "which": "cursor",
        "process": ["cursor.exe"],
        "standard": True,
    },
    "PyCharm": {
        "paths": [r"%ProgramFiles%\JetBrains\PyCharm*\bin\pycharm64.exe"],
        "process": ["pycharm64.exe"],
        "standard": True,
    },
    "Notepad": {
        "which": "notepad.exe",
        "paths": [r"%SystemRoot%\notepad.exe"],
        "process": ["notepad.exe"],
        "standard": True,
    },
    "Calculator": {
        "which": "calc.exe",
        "paths": [r"%SystemRoot%\System32\calc.exe"],
        "process": ["calculatorapp.exe", "calc.exe"],
        "standard": True,
    },
    "Paint": {
        "which": "mspaint.exe",
        "uwp_match": "microsoft.paint",
        "process": ["mspaint.exe"],
        "standard": True,
    },
    "Photos": {
        "uwp_match": "microsoft.windows.photos",
        "uri": "ms-photos:",
        "process": ["photos.exe", "microsoft.photos.exe"],
        "standard": True,
    },
    "Settings": {
        "uri": "ms-settings:",
        "process": ["systemsettings.exe"],
        "standard": True,
    },
    "Task Manager": {
        "which": "taskmgr.exe",
        "paths": [r"%SystemRoot%\System32\Taskmgr.exe"],
        "process": ["taskmgr.exe"],
        "standard": True,
    },
    "Snipping Tool": {
        "which": "snippingtool.exe",
        "uwp_match": "screensketch",
        "process": ["snippingtool.exe"],
        "standard": True,
    },
    "Spotify": {
        "paths": [r"%APPDATA%\Spotify\Spotify.exe"],
        "uwp_match": "spotify",
        "process": ["spotify.exe"],
        "standard": True,
    },
    "Discord": {
        "paths": [r"%LOCALAPPDATA%\Discord\Update.exe"],
        "process": ["discord.exe"],
        "standard": True,
    },
    "Microsoft Word": {
        "paths": [
            r"%ProgramFiles%\Microsoft Office\root\Office16\WINWORD.EXE",
            r"%ProgramFiles(x86)%\Microsoft Office\root\Office16\WINWORD.EXE",
        ],
        "process": ["winword.exe"],
        "standard": True,
    },
    "Microsoft Excel": {
        "paths": [
            r"%ProgramFiles%\Microsoft Office\root\Office16\EXCEL.EXE",
            r"%ProgramFiles(x86)%\Microsoft Office\root\Office16\EXCEL.EXE",
        ],
        "process": ["excel.exe"],
        "standard": True,
    },
    "PowerPoint": {
        "paths": [
            r"%ProgramFiles%\Microsoft Office\root\Office16\POWERPNT.EXE",
            r"%ProgramFiles(x86)%\Microsoft Office\root\Office16\POWERPNT.EXE",
        ],
        "process": ["powerpnt.exe"],
        "standard": True,
    },
    "Outlook": {
        "paths": [
            r"%ProgramFiles%\Microsoft Office\root\Office16\OUTLOOK.EXE",
            r"%ProgramFiles(x86)%\Microsoft Office\root\Office16\OUTLOOK.EXE",
        ],
        "uwp_match": "outlookforwindows",
        "process": ["outlook.exe", "olk.exe"],
        "standard": True,
    },
}

WORKSPACE_EXTENSIONS = {
    "swift", "java", "py", "ts", "tsx", "js", "jsx", "css", "html", "md",
    "txt", "c", "cpp", "h", "json", "rs", "go", "ps1", "bat", "cs",
}
SKIP_DIRS = {"node_modules", "build", "target", "dist", "venv", ".venv", "vendor", "__pycache__", ".git"}

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_start_apps_cache: dict[str, Any] = {"ts": 0.0, "apps": []}
_gpu_cache: dict[str, str] = {"name": ""}


def ps_quote(value: str | Path) -> str:
    """Escape a string/path for safe embedding inside PowerShell single-quoted literals."""
    return str(value).replace("'", "''")


def _run_ps(script: str, timeout: int = 20) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=_NO_WINDOW,
    )


def _get_start_apps(force: bool = False) -> list[dict[str, str]]:
    now = time.time()
    if not force and _start_apps_cache["apps"] and (now - _start_apps_cache["ts"] < 120):
        return _start_apps_cache["apps"]
    try:
        res = _run_ps("Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress", timeout=10)
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            if isinstance(data, dict):
                data = [data]
            apps = [{"name": str(d.get("Name", "")), "appId": str(d.get("AppID", ""))} for d in data if d.get("AppID")]
            _start_apps_cache["apps"] = apps
            _start_apps_cache["ts"] = now
            return apps
    except Exception:
        pass
    return _start_apps_cache["apps"]


def _expand_exe_path(pattern: str) -> str | None:
    expanded = os.path.expandvars(pattern)
    if "*" in expanded:
        parent = Path(expanded).parent
        if "*" in str(parent):
            # Support one wildcard segment (e.g. PyCharm*)
            gp = parent.parent
            if gp.exists():
                for match in gp.glob(parent.name + "/" + Path(expanded).name):
                    if match.is_file():
                        return str(match)
        return None
    return expanded if os.path.isfile(expanded) else None


def _lookup_app_path_registry(exe_name: str) -> str | None:
    if os.name != "nt" or not exe_name:
        return None
    try:
        import winreg

        subkey = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, subkey) as k:
                    val, _ = winreg.QueryValueEx(k, None)
                    expanded = os.path.expandvars(str(val).strip().strip('"'))
                    if expanded and os.path.isfile(expanded):
                        return expanded
            except OSError:
                continue
    except Exception:
        pass
    return None


def resolve_app(raw_name: str) -> dict[str, Any]:
    if not valid_app_name(raw_name):
        raise MitraProblem("Use an application name without a path or commands.")
    name = canonical_app_name(raw_name) or clean(raw_name)
    spec = WINDOWS_APPS.get(name)

    if spec:
        for p in spec.get("paths", []):
            hit = _expand_exe_path(p)
            if hit:
                return {"name": name, "kind": "exe", "target": hit, "process": spec.get("process", []), "standard": True}
        if spec.get("which"):
            w = shutil.which(spec["which"])
            if w:
                return {"name": name, "kind": "exe", "target": w, "process": spec.get("process", []), "standard": True}
        for proc_name in spec.get("process", []):
            reg_hit = _lookup_app_path_registry(proc_name)
            if reg_hit:
                return {"name": name, "kind": "exe", "target": reg_hit, "process": spec.get("process", []), "standard": True}
        if spec.get("uwp_match"):
            needle = spec["uwp_match"].lower()
            for entry in _get_start_apps():
                if needle in entry["appId"].lower() or needle in entry["name"].lower():
                    return {"name": name, "kind": "uwp", "target": entry["appId"], "process": spec.get("process", []), "standard": True}
        if spec.get("uri"):
            return {"name": name, "kind": "uri", "target": spec["uri"], "process": spec.get("process", []), "standard": True}
        if spec.get("web_fallback"):
            return {"name": name, "kind": "uri", "target": spec["web_fallback"], "process": [], "standard": False}

    # Check Start Apps exact/fuzzy match for any installed Windows app
    target_w = words(name)
    exact = [e for e in _get_start_apps() if words(e["name"]) == target_w]
    if len(exact) == 1:
        return {"name": exact[0]["name"], "kind": "uwp", "target": exact[0]["appId"], "process": [], "standard": False}

    # Check PATH safely
    w = shutil.which(name) or shutil.which(name + ".exe")
    if w and w.lower().endswith(".exe"):
        return {"name": name, "kind": "exe", "target": w, "process": [Path(w).name.lower()], "standard": False}

    raise MitraProblem(f"I couldn’t find {name} installed on this PC. Check the application name.")


def app_registry_snapshot() -> list[dict[str, Any]]:
    items = []
    start_apps = _get_start_apps()
    for name, spec in sorted(WINDOWS_APPS.items()):
        installed = False
        kind = ""
        for p in spec.get("paths", []):
            if _expand_exe_path(p):
                installed = True
                kind = "exe"
                break
        if not installed and spec.get("which") and shutil.which(spec["which"]):
            installed = True
            kind = "exe"
        if not installed and spec.get("uwp_match"):
            needle = spec["uwp_match"].lower()
            if any(needle in e["appId"].lower() or needle in e["name"].lower() for e in start_apps):
                installed = True
                kind = "uwp"
        if not installed and spec.get("uri") and name in ("Settings", "Photos"):
            installed = True
            kind = "uri"
        items.append({"name": name, "installed": installed, "kind": kind or "absent"})
    return items


def _enum_windows_with_pids() -> list[tuple[int, int, str]]:
    if os.name != "nt":
        return []
    results: list[tuple[int, int, str]] = []
    user32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title:
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        results.append((hwnd, pid.value, title))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return results


def _process_names_by_pid() -> dict[int, str]:
    try:
        import psutil

        return {p.pid: (p.info["name"] or "").lower() for p in psutil.process_iter(["name"])}
    except Exception:
        return {}


def _focus_hwnd(hwnd: int) -> bool:
    try:
        user32 = ctypes.windll.user32
        SW_RESTORE = 9
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def launch_app(target: dict[str, Any]) -> str:
    name = target["name"]
    kind = target["kind"]
    val = target["target"]
    if kind == "exe":
        if name == "Discord" and val.lower().endswith("update.exe"):
            subprocess.Popen([val, "--processStart", "Discord.exe"], close_fds=True)
        else:
            subprocess.Popen([val], close_fds=True)
    elif kind == "uwp":
        if os.path.isfile(val):
            subprocess.Popen([val], close_fds=True)
        else:
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{val}"], close_fds=True)
    elif kind == "uri":
        if val.startswith("http://") or val.startswith("https://"):
            webbrowser.open(val)
        else:
            os.startfile(val)  # type: ignore[attr-defined]
    else:
        raise MitraProblem(f"Unsupported launch target for {name}.")

    # Best-effort focus/PID verification
    procs = set(p.lower() for p in target.get("process", []))
    name_l = name.lower()
    for _ in range(18):
        time.sleep(0.15)
        wins = _enum_windows_with_pids()
        pmap = _process_names_by_pid()
        for hwnd, pid, title in wins:
            pname = pmap.get(pid, "")
            if (procs and pname in procs) or (name_l in title.lower() and "mitra" not in title.lower()):
                _focus_hwnd(hwnd)
                return f"Opened {name} · PID {pid}"
    return f"Launched {name}"


def switch_window(raw_name: str | None) -> str:
    wins = [(h, p, t) for h, p, t in _enum_windows_with_pids() if "mitra" not in t.lower()]
    if not wins:
        raise MitraProblem("No other open desktop windows found.")
    if not raw_name:
        hwnd, pid, title = wins[0]
        _focus_hwnd(hwnd)
        return f"Switched to {title[:60]} · PID {pid}"

    name = canonical_app_name(raw_name) or clean(raw_name)
    spec = WINDOWS_APPS.get(name, {})
    procs = set(p.lower() for p in spec.get("process", []))
    pmap = _process_names_by_pid()
    needle = name.lower()
    for hwnd, pid, title in wins:
        pname = pmap.get(pid, "")
        if (procs and pname in procs) or needle in title.lower() or needle in pname:
            _focus_hwnd(hwnd)
            return f"Switched to {title[:60]} · PID {pid}"
    raise MitraProblem(f"Couldn’t find an open window matching {name}.")


def close_app(raw_name: str) -> str:
    name = canonical_app_name(raw_name) or clean(raw_name)
    if name.lower() == "mitra":
        raise MitraProblem("Use close button or exit command to close MITRA itself.")
    spec = WINDOWS_APPS.get(name, {})
    procs = set(p.lower() for p in spec.get("process", []))
    pmap = _process_names_by_pid()
    needle = name.lower()
    matched = []
    for hwnd, pid, title in _enum_windows_with_pids():
        if "mitra" in title.lower():
            continue
        pname = pmap.get(pid, "")
        if (procs and pname in procs) or needle in title.lower() or (pname and needle == pname.replace(".exe", "")):
            matched.append((hwnd, pid, title))
    if not matched:
        raise MitraProblem(f"{name} is not currently running with a visible window.")
    user32 = ctypes.windll.user32
    WM_CLOSE = 0x0010
    for hwnd, _pid, _title in matched:
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    time.sleep(0.6)
    return f"Sent close request to {name} ({len(matched)} window{'s' if len(matched) != 1 else ''})."


def open_youtube() -> str:
    url = "https://www.youtube.com"
    webbrowser.open(url)
    return "Opened YouTube in your default browser."


def _incognito_flag(browser_name: str) -> list[str]:
    low = browser_name.lower()
    if "edge" in low:
        return ["--inprivate"]
    if "firefox" in low:
        return ["-private-window"]
    return ["--incognito"]


def _send_hotkey(*vk_codes: int) -> None:
    if os.name != "nt":
        return
    user32 = ctypes.windll.user32
    KEYEVENTF_KEYUP = 0x0002
    pressed: list[int] = []
    try:
        for vk in vk_codes:
            user32.keybd_event(vk, 0, 0, 0)
            pressed.append(vk)
            time.sleep(0.02)
    finally:
        for vk in reversed(pressed):
            user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.01)


def _find_window_for_target(target: dict[str, Any]) -> tuple[int, int, str] | None:
    procs = {p.lower() for p in target.get("process", [])}
    name_l = target["name"].lower()
    wins = _enum_windows_with_pids()
    pmap = _process_names_by_pid()
    for hwnd, pid, title in wins:
        if "mitra" in title.lower():
            continue
        pname = pmap.get(pid, "")
        if (procs and pname in procs) or name_l in title.lower():
            return hwnd, pid, title
    return None


def open_url_in_browser(url: str, browser: str | None = None, incognito: bool = False) -> str:
    safe_url = clean(url)
    if not re.match(r"^https?://[^\s]+$", safe_url, re.IGNORECASE):
        raise MitraProblem("Only http:// and https:// URLs can be opened in a browser.")
    if not browser:
        if incognito:
            for fallback_b in ("Google Chrome", "Microsoft Edge", "Brave Browser", "Mozilla Firefox"):
                try:
                    t = resolve_app(fallback_b)
                    if t["kind"] == "exe":
                        subprocess.Popen([t["target"], *_incognito_flag(t["name"]), safe_url], close_fds=True)
                        return f"Opened {safe_url} in {t['name']} (incognito)."
                except MitraProblem:
                    continue
        if os.name == "nt":
            os.startfile(safe_url)  # type: ignore[attr-defined]
        else:
            webbrowser.open(safe_url)
        return f"Opened {safe_url} in your default browser."

    target = resolve_app(browser)
    flags = _incognito_flag(target["name"]) if incognito else []
    if target["kind"] == "exe":
        subprocess.Popen([target["target"], *flags, safe_url], close_fds=True)
        for _ in range(10):
            time.sleep(0.12)
            hit = _find_window_for_target(target)
            if hit:
                _focus_hwnd(hit[0])
                break
        mode = " (incognito)" if incognito else ""
        return f"Opened {safe_url} in {target['name']}{mode}."
    webbrowser.open(safe_url)
    return f"Opened {safe_url} in your default browser."


def browser_action(action: str, browser: str | None = None) -> str:
    act = clean(action).lower()
    if act not in ("new_tab", "incognito", "close_tab", "reopen_tab"):
        raise MitraProblem(f"Unsupported browser action: {action}")

    target: dict[str, Any] | None = None
    if browser:
        target = resolve_app(browser)
    else:
        for cand in ("Google Chrome", "Microsoft Edge", "Brave Browser", "Mozilla Firefox", "Opera"):
            try:
                t = resolve_app(cand)
                if _find_window_for_target(t):
                    target = t
                    break
            except MitraProblem:
                continue
        if not target:
            for cand in ("Google Chrome", "Microsoft Edge"):
                try:
                    target = resolve_app(cand)
                    break
                except MitraProblem:
                    continue
    if not target:
        raise MitraProblem("No supported browser found on this PC.")

    if act == "incognito":
        if target["kind"] != "exe":
            raise MitraProblem(f"Could not launch incognito mode for {target['name']}.")
        subprocess.Popen([target["target"], *_incognito_flag(target["name"])], close_fds=True)
        return f"Opened incognito window in {target['name']}."

    hit = _find_window_for_target(target)
    if act == "new_tab":
        if hit:
            _focus_hwnd(hit[0])
            time.sleep(0.15)
            _send_hotkey(0x11, 0x54)  # Ctrl+T
            return f"Opened a new tab in {target['name']}."
        if target["kind"] == "exe":
            subprocess.Popen([target["target"]], close_fds=True)
            return f"Launched {target['name']} with a new tab."
        raise MitraProblem(f"Couldn’t launch {target['name']}.")

    if not hit:
        raise MitraProblem(f"{target['name']} does not have an open window.")
    _focus_hwnd(hit[0])
    time.sleep(0.15)
    if act == "close_tab":
        _send_hotkey(0x11, 0x57)  # Ctrl+W
        return f"Closed active tab in {target['name']}."
    # reopen_tab
    _send_hotkey(0x11, 0x10, 0x54)  # Ctrl+Shift+T
    return f"Reopened closed tab in {target['name']}."


def open_path_in_app(path: Path, app_name: str) -> str:
    p = path.resolve()
    if not p.exists():
        raise MitraProblem(f"Path not found: {path}")
    target = resolve_app(app_name)
    name = target["name"]
    if name == "File Explorer":
        subprocess.Popen(["explorer.exe", str(p)], close_fds=True)
        return f"Opened {p.name or str(p)} in File Explorer."
    if name == "Notepad" and p.is_dir():
        raise MitraProblem("Notepad can only open files, not folders. Try VS Code or File Explorer.")
    if target["kind"] != "exe":
        raise MitraProblem(f"{name} cannot be launched with a path directly.")
    exe = target["target"]
    if exe.lower().endswith((".cmd", ".bat")):
        subprocess.Popen(["cmd.exe", "/c", exe, str(p)], close_fds=True, creationflags=_NO_WINDOW)
    else:
        subprocess.Popen([exe, str(p)], close_fds=True)
    return f"Opened {p.name or str(p)} in {name}."


def prepare_whatsapp_draft(contact: str, message: str | None) -> str:
    try:
        target = resolve_app("WhatsApp")
        launch_app(target)
    except Exception:
        webbrowser.open("https://web.whatsapp.com")
    if message:
        # Copy message to clipboard safely for fast paste in WhatsApp Desktop
        copy_to_clipboard(message)
        return f"WhatsApp opened. Draft for {contact} copied to clipboard — select {contact} and press Ctrl+V, then Enter."
    return f"WhatsApp opened. Search for {contact} to open the chat."


def handoff_whatsapp_message(contact: str, message: str) -> str:
    copy_to_clipboard(message)
    encoded = urllib.parse.quote(message)
    try:
        target = resolve_app("WhatsApp")
        if target["kind"] == "uwp":
            # Open whatsapp://send?text=... works reliably on WhatsApp Desktop without auto-sending
            os.startfile(f"whatsapp://send?text={encoded}")  # type: ignore[attr-defined]
            return f"Approved draft opened in WhatsApp for {contact} (also copied to clipboard). Select {contact} and press Send."
    except Exception:
        pass
    webbrowser.open(f"https://web.whatsapp.com/send?text={encoded}")
    return f"Approved draft opened in WhatsApp Web for {contact}. Select {contact} and press Send."


def copy_to_clipboard(text: str) -> None:
    try:
        p = subprocess.Popen(["clip"], stdin=subprocess.PIPE, creationflags=_NO_WINDOW)
        p.communicate(input=text.encode("utf-16le"), timeout=3)
    except Exception:
        pass


# MARK: - Folders & Files
def resolve_folder_path(key: str) -> Path:
    home = Path.home()
    mapping = {
        "downloads": home / "Downloads",
        "documents": home / "Documents",
        "desktop": home / "Desktop",
        "applications": Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
        "home": home,
    }
    if key in mapping:
        return mapping[key]
    p = Path(key)
    if p.exists() and p.is_dir():
        return p.resolve()
    raise MitraProblem(f"Folder not found: {key}")


def open_folder(target: str) -> tuple[str, Path]:
    path = resolve_folder_path(target)
    subprocess.Popen(["explorer.exe", str(path)], close_fds=True)
    return path.name or str(path), path


def list_workspace_files(root: Path, limit: int = 1500) -> list[dict[str, Any]]:
    found: list[tuple[float, Path]] = []
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            for fn in filenames:
                if fn.startswith("."):
                    continue
                low = fn.lower()
                if matches(low, r"secret|credential|lock\.json|password|token|keychain"):
                    continue
                p = Path(dirpath) / fn
                ext = p.suffix.lstrip(".").lower()
                if ext not in WORKSPACE_EXTENSIONS:
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                found.append((st.st_mtime, p))
                if len(found) >= limit:
                    break
            if len(found) >= limit:
                break
    except OSError:
        return []
    found.sort(key=lambda item: item[0], reverse=True)
    out = []
    root_resolved = root.resolve()
    for mtime, p in found:
        try:
            rel = str(p.resolve().relative_to(root_resolved))
        except ValueError:
            rel = str(p)
        out.append({"path": str(p), "rel": rel, "name": p.name, "mtime": mtime})
    return out


def read_workspace_file(file_path: Path, root: Path) -> str:
    r_root = root.resolve()
    r_file = file_path.resolve(strict=True)
    try:
        r_file.relative_to(r_root)
    except ValueError:
        raise MitraProblem("File is outside the selected project.")
    if not r_file.is_file() or r_file.stat().st_size > 256_000:
        raise MitraProblem("Choose a small text file (< 256 KB) inside the selected project.")
    ext = r_file.suffix.lstrip(".").lower()
    if ext not in WORKSPACE_EXTENSIONS:
        raise MitraProblem(f"Unsupported file extension .{ext}.")
    if matches(r_file.name.lower(), r"secret|credential|password|token|\.env$|\.pem$|\.key$"):
        raise MitraProblem("Refusing to read potentially sensitive file.")
    return r_file.read_text(encoding="utf-8", errors="replace")


def search_files(query: str, folder_hint: str | None, project_root: Path | None) -> list[Path]:
    needle = clean(query).lower().strip("*")
    if not needle:
        return []
    if folder_hint == "project" and project_root:
        roots = [project_root]
    elif folder_hint in ("downloads", "documents", "desktop"):
        roots = [resolve_folder_path(folder_hint)]
    else:
        roots = [r for r in [project_root, Path.home() / "Downloads", Path.home() / "Documents", Path.home() / "Desktop"] if r and r.exists()]
    hits: list[Path] = []
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            for fn in filenames:
                if needle in fn.lower():
                    hits.append(Path(dirpath) / fn)
                    if len(hits) >= 25:
                        return hits
    return hits


def propose_organize_folder(folder: Path) -> list[dict[str, str]]:
    groups = {
        "PDFs": {"pdf"},
        "Images": {"jpg", "jpeg", "png", "heic", "webp", "gif"},
        "Documents": {"txt", "docx", "pages", "md", "pptx", "xlsx"},
        "Archives": {"zip", "tar", "gz", "7z", "rar"},
    }
    moves: list[dict[str, str]] = []
    if not folder.exists():
        return moves
    for item in folder.iterdir():
        if not item.is_file() or item.name.startswith("."):
            continue
        ext = item.suffix.lstrip(".").lower()
        for group, exts in groups.items():
            if ext in exts:
                target = folder / group / item.name
                if not target.exists():
                    moves.append({"source": str(item), "target": str(target), "group": group})
                break
    return moves


def apply_file_moves(moves: list[dict[str, str]]) -> list[dict[str, str]]:
    undo_list: list[dict[str, str]] = []
    for m in moves:
        src = Path(m["source"])
        dst = Path(m["target"])
        if not src.exists() or not src.is_file() or dst.exists():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        if not dst.exists() or src.exists():
            raise MitraProblem(f"Move could not be verified: {src.name}")
        undo_list.append({"source": str(dst), "target": str(src)})
    return undo_list


def run_project_check(root: Path, selected_file: Path | None, command_hint: str | None = None) -> str:
    if command_hint == "git status":
        git_exe = shutil.which("git")
        if not git_exe:
            raise MitraProblem("git is not installed on PATH.")
        cmd = [git_exe, "status", "--short"]
    elif selected_file and selected_file.suffix.lower() == ".py":
        _ = read_workspace_file(selected_file, root)
        py_exe = shutil.which("python") or shutil.which("py")
        if not py_exe:
            raise MitraProblem("Python not found.")
        cmd = [py_exe, "-I", "-S", "-B", "-c", "import ast,sys; ast.parse(open(sys.argv[1], encoding='utf-8').read())", str(selected_file)]
    elif selected_file and selected_file.suffix.lower() == ".js":
        _ = read_workspace_file(selected_file, root)
        node_exe = shutil.which("node")
        if not node_exe:
            raise MitraProblem("Node.js not found.")
        cmd = [node_exe, "--check", str(selected_file)]
    elif (root / "package.json").exists():
        manifest = json.loads(read_workspace_file(root / "package.json", root))
        if not (manifest.get("scripts") or {}).get("test"):
            raise MitraProblem("No npm test script found. Select a .py or .js file to check syntax.")
        npm_exe = shutil.which("npm.cmd") or shutil.which("npm")
        if not npm_exe:
            raise MitraProblem("npm not found.")
        cmd = [npm_exe, "--offline", "--ignore-scripts", "test"]
    else:
        raise MitraProblem("Choose a .py or .js file for syntax checking, or a project with npm test.")

    with tempfile.TemporaryDirectory() as tmp:
        env = {
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
            "PATH": os.environ.get("PATH", ""),
            "TEMP": tmp,
            "TMP": tmp,
            "CI": "true",
        }
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(root),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=45,
                creationflags=_NO_WINDOW,
            )
        except subprocess.TimeoutExpired:
            raise MitraProblem("Check cancelled or timed out (45s).")
    output = ((proc.stdout or "") + (proc.stderr or ""))[:8192]
    label = " ".join(Path(c).name if i == 0 else c for i, c in enumerate(cmd))
    result = f"Exit {proc.returncode} • {label}\n{output}".strip()
    if proc.returncode != 0:
        raise MitraProblem(result)
    return result


# MARK: - Volume Control (CoreAudio C# + SendInput fallback)
_VOLUME_CS = r"""
using System;
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {
    int RegisterControlChangeNotify(IntPtr pNotify);
    int UnregisterControlChangeNotify(IntPtr pNotify);
    int GetChannelCount(out int pnChannelCount);
    int SetMasterVolumeLevel(float fLevelDB, ref Guid pguidEventContext);
    int SetMasterVolumeLevelScalar(float fLevel, ref Guid pguidEventContext);
    int GetMasterVolumeLevel(out float pfLevelDB);
    int GetMasterVolumeLevelScalar(out float pfLevel);
    int SetChannelVolumeLevel(uint nChannel, float fLevelDB, ref Guid pguidEventContext);
    int SetChannelVolumeLevelScalar(uint nChannel, float fLevel, ref Guid pguidEventContext);
    int GetChannelVolumeLevel(uint nChannel, out float pfLevelDB);
    int GetChannelVolumeLevelScalar(uint nChannel, out float pfLevel);
    int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, ref Guid pguidEventContext);
    int GetMute([MarshalAs(UnmanagedType.Bool)] out bool pbMute);
}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice {
    int Activate(ref Guid id, int clsCtx, int activationParams, out IAudioEndpointVolume aev);
}
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator {
    int EnumAudioEndpoints(int dataFlow, int stateMask, out IntPtr ppDevices);
    int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ppDevice);
}
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
class MMDeviceEnumeratorComObject {}
public static class MitraVol {
    static IAudioEndpointVolume GetVol() {
        var enumerator = new MMDeviceEnumeratorComObject() as IMMDeviceEnumerator;
        IMMDevice dev;
        enumerator.GetDefaultAudioEndpoint(0, 1, out dev);
        var iid = typeof(IAudioEndpointVolume).GUID;
        IAudioEndpointVolume vol;
        dev.Activate(ref iid, 23, 0, out vol);
        return vol;
    }
    public static float Get() { float l; GetVol().GetMasterVolumeLevelScalar(out l); return l; }
    public static bool GetMute() { bool m; GetVol().GetMute(out m); return m; }
    public static void Set(float l) { var g = Guid.Empty; GetVol().SetMasterVolumeLevelScalar(Math.Max(0f, Math.Min(1f, l)), ref g); }
    public static void SetMute(bool m) { var g = Guid.Empty; GetVol().SetMute(m, ref g); }
}
"""


def adjust_volume(action: str, level: float | None = None) -> str:
    if os.name != "nt":
        raise MitraProblem("Volume control is only supported on Windows.")
    if action == "set" and level is not None:
        val = max(0.0, min(1.0, float(level)))
        ps_cmd = f"Add-Type -TypeDefinition @'\n{_VOLUME_CS}\n'@; [MitraVol]::Set({val:.3f}); [MitraVol]::SetMute($false); [Math]::Round([MitraVol]::Get()*100)"
    elif action == "up":
        ps_cmd = f"Add-Type -TypeDefinition @'\n{_VOLUME_CS}\n'@; $c=[MitraVol]::Get(); [MitraVol]::Set([Math]::Min(1.0,$c+0.10)); [MitraVol]::SetMute($false); [Math]::Round([MitraVol]::Get()*100)"
    elif action == "down":
        ps_cmd = f"Add-Type -TypeDefinition @'\n{_VOLUME_CS}\n'@; $c=[MitraVol]::Get(); [MitraVol]::Set([Math]::Max(0.0,$c-0.10)); [Math]::Round([MitraVol]::Get()*100)"
    elif action == "mute":
        ps_cmd = f"Add-Type -TypeDefinition @'\n{_VOLUME_CS}\n'@; [MitraVol]::SetMute($true); 'muted'"
    elif action == "unmute":
        ps_cmd = f"Add-Type -TypeDefinition @'\n{_VOLUME_CS}\n'@; [MitraVol]::SetMute($false); [Math]::Round([MitraVol]::Get()*100)"
    else:
        raise MitraProblem(f"Unknown volume action: {action}")
    try:
        res = _run_ps(ps_cmd, timeout=15)
        if res.returncode == 0:
            out = res.stdout.strip().splitlines()[-1] if res.stdout.strip() else ""
            if action == "mute":
                return "Audio muted."
            return f"System volume set to {out}%."
    except Exception:
        pass
    # Fallback via virtual media keys
    VK_MAP = {"mute": 0xAD, "unmute": 0xAD, "down": 0xAE, "up": 0xAF}
    vk = VK_MAP.get(action)
    if vk:
        user32 = ctypes.windll.user32
        reps = 4 if action in ("up", "down") else 1
        for _ in range(reps):
            user32.keybd_event(vk, 0, 0, 0)
            user32.keybd_event(vk, 0, 2, 0)
        return f"Adjusted system volume ({action})."
    raise MitraProblem("Could not adjust Windows volume.")


# MARK: - Screenshot & WinRT Screen OCR
def take_screenshot() -> Path:
    desktop = Path.home() / "Desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = desktop / f"Mitra-Screenshot-{ts}.png"
    try:
        from PIL import ImageGrab

        img = ImageGrab.grab(all_screens=False)
        img.save(str(out_path), "PNG")
        if out_path.exists():
            return out_path
    except Exception:
        pass
    # PowerShell System.Drawing fallback
    ps = (
        "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
        "$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
        "$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height; "
        "$g = [System.Drawing.Graphics]::FromImage($bmp); "
        "$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size); "
        f"$bmp.Save('{ps_quote(out_path)}', [System.Drawing.Imaging.ImageFormat]::Png); "
        "$g.Dispose(); $bmp.Dispose()"
    )
    res = _run_ps(ps, timeout=15)
    if res.returncode != 0 or not out_path.exists():
        raise MitraProblem("Could not capture screenshot.")
    return out_path


def read_screen_ocr() -> str:
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tmp_png = Path(tf.name)
    try:
        # Grab primary screen to temp PNG
        grabbed = False
        try:
            from PIL import ImageGrab

            img = ImageGrab.grab(all_screens=False)
            img.save(str(tmp_png), "PNG")
            grabbed = tmp_png.exists() and tmp_png.stat().st_size > 0
        except Exception:
            pass
        if not grabbed:
            ps_grab = (
                "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
                "$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
                "$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height; "
                "$g = [System.Drawing.Graphics]::FromImage($bmp); "
                "$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size); "
                f"$bmp.Save('{ps_quote(tmp_png)}', [System.Drawing.Imaging.ImageFormat]::Png); "
                "$g.Dispose(); $bmp.Dispose()"
            )
            _run_ps(ps_grab, timeout=15)

        ps_ocr = rf"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Foundation, ContentType=WindowsRuntime]
function Await($op, $t) {{
    $m = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{ $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -like 'IAsyncOperation*' }} | Select-Object -First 1
    $task = $m.MakeGenericMethod($t).Invoke($null, @($op))
    $task.Wait() | Out-Null
    $task.Result
}}
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{ps_quote(tmp_png)}')) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$result = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
Write-Output $result.Text
"""
        res = _run_ps(ps_ocr, timeout=25)
        if res.returncode != 0:
            raise MitraProblem(f"Windows OCR failed: {res.stderr.strip()[:200]}")
        text = res.stdout.strip()
        return text if text else "(No readable text detected on the primary screen.)"
    finally:
        try:
            tmp_png.unlink(missing_ok=True)
        except OSError:
            pass


# MARK: - Native Notifications, Folder Picker, Voices, Startup
def notify_windows(title: str, message: str) -> None:
    if os.name != "nt":
        return
    t = ps_quote(title)
    m = ps_quote(message)
    ps = (
        "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
        "$n = New-Object System.Windows.Forms.NotifyIcon; "
        "$n.Icon = [System.Drawing.SystemIcons]::Information; "
        "$n.Visible = $true; "
        f"$n.ShowBalloonTip(5000, '{t}', '{m}', [System.Windows.Forms.ToolTipIcon]::Info); "
        "Start-Sleep -Seconds 6; $n.Dispose()"
    )
    threading.Thread(target=lambda: _run_ps(ps, timeout=15), daemon=True).start()


def pick_folder_dialog() -> str | None:
    if os.name != "nt":
        return None
    ps = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
        "$d.Description = 'Select a trusted project folder for MITRA'; "
        "$d.ShowNewFolderButton = $false; "
        "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.SelectedPath }"
    )
    res = _run_ps(ps, timeout=120)
    if res.returncode == 0 and res.stdout.strip():
        return res.stdout.strip()
    return None


def list_sapi_voices() -> list[dict[str, str]]:
    if os.name != "nt":
        return []
    try:
        ps = (
            "Add-Type -AssemblyName System.Speech; "
            "(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() | "
            "ForEach-Object { @{ name=$_.VoiceInfo.Name; culture=$_.VoiceInfo.Culture.Name; gender=$_.VoiceInfo.Gender.ToString() } } | "
            "ConvertTo-Json -Compress"
        )
        res = _run_ps(ps, timeout=8)
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            return [data] if isinstance(data, dict) else data
    except Exception:
        pass
    return []


def speak_sapi(text: str, voice_name: str = "", rate: int = 0) -> None:
    if os.name != "nt" or not text.strip():
        return
    clean_text = ps_quote(text)
    v_line = f"$s.SelectVoice('{ps_quote(voice_name)}');" if voice_name else ""
    ps = f"Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; {v_line} $s.Rate = {max(-5, min(5, int(rate)))}; $s.Speak('{clean_text}')"
    threading.Thread(target=lambda: _run_ps(ps, timeout=60), daemon=True).start()


def startup_shortcut_path() -> Path:
    return Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\Startup\MITRA.lnk"


def is_startup_enabled() -> bool:
    return startup_shortcut_path().exists()


def set_startup_enabled(enabled: bool, bat_path: Path) -> bool:
    lnk = startup_shortcut_path()
    if not enabled:
        lnk.unlink(missing_ok=True)
        return False
    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{ps_quote(lnk)}'); "
        f"$s.TargetPath = '{ps_quote(bat_path)}'; "
        f"$s.WorkingDirectory = '{ps_quote(bat_path.parent)}'; "
        "$s.Description = 'Launch MITRA 6 for Windows'; "
        "$s.Save()"
    )
    res = _run_ps(ps, timeout=10)
    return res.returncode == 0 and lnk.exists()


# MARK: - Hardware & Telemetry
def gpu_name() -> str:
    if _gpu_cache["name"]:
        return _gpu_cache["name"]
    try:
        res = _run_ps("(Get-CimInstance Win32_VideoController | Select-Object -First 1 -ExpandProperty Name)", timeout=5)
        if res.returncode == 0 and res.stdout.strip():
            _gpu_cache["name"] = " ".join(res.stdout.strip().split())
            return _gpu_cache["name"]
    except Exception:
        pass
    _gpu_cache["name"] = "Integrated GPU"
    return _gpu_cache["name"]


def telemetry_snapshot() -> dict[str, Any]:
    cpu = 0.0
    sys_used_gib = 0.0
    sys_total_gib = 0.0
    app_ram_mb = 0.0
    battery_pct: int | None = None
    power_source = "AC"
    disk_free_gib = 0.0

    try:
        import psutil

        vm = psutil.virtual_memory()
        sys_total_gib = vm.total / (1 << 30)
        sys_used_gib = vm.used / (1 << 30)
        proc = psutil.Process(os.getpid())
        app_ram_mb = proc.memory_info().rss / (1 << 20)
        cpu = proc.cpu_percent(interval=None)
        batt = psutil.sensors_battery()
        if batt is not None:
            battery_pct = int(round(batt.percent))
            power_source = "Plugged in" if batt.power_plugged else "Battery"
        du = psutil.disk_usage(str(Path.home()))
        disk_free_gib = du.free / (1 << 30)
    except Exception:
        try:
            du = shutil.disk_usage(str(Path.home()))
            disk_free_gib = du.free / (1 << 30)
        except OSError:
            pass

    return {
        "os": f"Windows {platform.release()} ({platform.version()})",
        "arch": platform.machine(),
        "gpuName": gpu_name(),
        "processCPUPercent": round(cpu, 1),
        "processMemoryMB": round(app_ram_mb, 1),
        "systemUsedGiB": round(sys_used_gib, 1),
        "systemTotalGiB": round(sys_total_gib, 1),
        "diskFreeGiB": round(disk_free_gib, 1),
        "batteryPercent": battery_pct,
        "powerSourceLabel": power_source,
        "energyImpactLabel": "Low" if cpu < 15 else ("Moderate" if cpu < 40 else "High"),
        "thermalLabel": "Nominal",
        "report": (
            f"Windows {platform.release()} ({platform.version()}) • {platform.machine()} • {gpu_name()}\n"
            f"{sys_total_gib:.1f} GiB RAM ({sys_used_gib:.1f} GiB used) • {disk_free_gib:.1f} GiB disk free"
        ),
    }


def permissions_snapshot() -> dict[str, Any]:
    return {
        "microphone": "Browser-managed",
        "windowsOcr": True,
        "screenCapture": True,
        "desktopAutomation": os.name == "nt",
        "reminders": "Local SQLite + Toast",
        "startupEnabled": is_startup_enabled(),
    }


# MARK: - Reminder time parsing
def parse_due_datetime(text: str) -> datetime:
    import datetime as dt

    now = dt.datetime.now()
    low = text.lower()
    # Relative minutes/hours: "in 10 minutes", "in 2 hours"
    m = re.search(r"\bin\s+(\d+)\s*(min|minute|minutes|hr|hour|hours|sec|second|seconds)\b", low)
    if m:
        amt = int(m.group(1))
        unit = m.group(2)
        if unit.startswith("sec"):
            return now + dt.timedelta(seconds=amt)
        if unit.startswith("min"):
            return now + dt.timedelta(minutes=amt)
        return now + dt.timedelta(hours=amt)

    base = now + (dt.timedelta(days=1) if ("tomorrow" in low or "repu" in low) else dt.timedelta(days=0))
    m_time = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", low)
    if m_time:
        hr = int(m_time.group(1))
        mn = int(m_time.group(2) or 0)
        ampm = m_time.group(3)
        if ampm == "pm" and hr < 12:
            hr += 12
        if ampm == "am" and hr == 12:
            hr = 0
        cand = base.replace(hour=min(23, hr), minute=min(59, mn), second=0, microsecond=0)
        if cand <= now:
            cand += dt.timedelta(days=1)
        return cand

    # Default: 1 hour from now
    return (now + dt.timedelta(hours=1)).replace(second=0, microsecond=0)
