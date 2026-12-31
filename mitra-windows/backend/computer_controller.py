"""MITRA 7 Centralized Windows Computer Control Engine.

Prefers the safest, most semantic method first:
  Method 1: Direct Windows OS APIs (ctypes, Win32, PowerShell/CIM, send2trash, psutil)
  Method 2: Semantic Windows UI Automation (`backend.tools.uia_tools` / pywinauto)
  Method 3: DPI-aware visual mouse & keyboard fallback (`pyautogui` with FAILSAFE=True)

Never disables PyAutoGUI fail-safe protections, never bypasses UAC/Defender, and never
logs sensitive clipboard text or passwords.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import socket
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from . import automation
from .core import MitraProblem, clean
from .tools import system_tools, uia_tools

# Short-cut canonical key names mapped cleanly for PyAutoGUI / hotkey combos
_SHORTCUT_MAP: dict[str, tuple[str, ...]] = {
    "copy": ("ctrl", "c"),
    "paste": ("ctrl", "v"),
    "cut": ("ctrl", "x"),
    "undo": ("ctrl", "z"),
    "redo": ("ctrl", "y"),
    "select_all": ("ctrl", "a"),
    "save": ("ctrl", "s"),
    "find": ("ctrl", "f"),
    "new_tab": ("ctrl", "t"),
    "close_tab": ("ctrl", "w"),
    "reopen_tab": ("ctrl", "shift", "t"),
    "tab": ("tab",),
    "enter": ("enter",),
    "escape": ("esc",),
    "esc": ("esc",),
}


def _enable_dpi_awareness() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-monitor DPI aware
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _load_pyautogui() -> Any:
    import pyautogui

    # Non-negotiable fail-safe: slamming cursor to top-left corner aborts automation immediately
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.05
    return pyautogui


def get_display_info() -> dict[str, Any]:
    """Return DPI-aware display geometry and monitor count."""
    _enable_dpi_awareness()
    if os.name != "nt":
        return {"width": 0, "height": 0, "monitors": 1, "virtualBounds": []}
    try:
        user32 = ctypes.windll.user32
        w = int(user32.GetSystemMetrics(0))
        h = int(user32.GetSystemMetrics(1))
        count = max(1, int(user32.GetSystemMetrics(80)))
        bounds: list[dict[str, int]] = []
        try:
            import mss

            _mss_cls = getattr(mss, "MSS", mss.mss)
            with _mss_cls() as sct:
                for idx, mon in enumerate(sct.monitors[1:], start=1):
                    bounds.append({
                        "index": idx,
                        "left": int(mon["left"]),
                        "top": int(mon["top"]),
                        "width": int(mon["width"]),
                        "height": int(mon["height"]),
                    })
        except Exception:
            bounds = [{"index": 1, "left": 0, "top": 0, "width": w, "height": h}]
        return {"width": w, "height": h, "monitors": count, "virtualBounds": bounds}
    except Exception:
        return {"width": 0, "height": 0, "monitors": 1, "virtualBounds": []}


def list_audio_endpoints() -> dict[str, list[dict[str, Any]]]:
    """Enumerate available microphone (input) and speaker (output) endpoints."""
    inputs: list[dict[str, Any]] = []
    outputs: list[dict[str, Any]] = []
    try:
        import sounddevice as sd

        devs = sd.query_devices()
        def_in, def_out = (sd.default.device[0], sd.default.device[1]) if sd.default.device is not None else (-1, -1)
        for idx, d in enumerate(devs):
            name = " ".join(str(d.get("name", "")).split())
            if "bthhfenum" in name.lower():
                continue
            if int(d.get("max_input_channels", 0)) > 0:
                inputs.append({"id": idx, "name": name, "default": idx == def_in})
            if int(d.get("max_output_channels", 0)) > 0:
                outputs.append({"id": idx, "name": name, "default": idx == def_out})
    except Exception:
        pass
    return {"microphones": inputs[:20], "speakers": outputs[:20]}


def network_status() -> dict[str, Any]:
    """Check local interface connectivity without transmitting private data."""
    online = False
    local_ip = ""
    interfaces: list[str] = []
    try:
        import psutil

        for name, stats in psutil.net_if_stats().items():
            if stats.isup and "loopback" not in name.lower():
                interfaces.append(name)
        for name, addrs in psutil.net_if_addrs().items():
            if name not in interfaces:
                continue
            for a in addrs:
                if getattr(a, "family", None) == socket.AF_INET and not a.address.startswith("127."):
                    local_ip = a.address
                    break
            if local_ip:
                break
    except Exception:
        pass
    try:
        with socket.create_connection(("1.1.1.1", 53), timeout=1.0):
            online = True
    except OSError:
        online = False
    return {"connected": online, "localIp": local_ip, "activeInterfaces": interfaces[:8]}


def get_running_apps(limit: int = 25) -> list[dict[str, Any]]:
    """Return running user-relevant processes sorted by memory usage."""
    items: list[dict[str, Any]] = []
    try:
        import psutil

        for proc in psutil.process_iter(["pid", "name", "memory_info"]):
            try:
                mi = proc.info.get("memory_info")
                rss_mb = round((mi.rss if mi else 0) / (1024 * 1024), 1)
                name = str(proc.info.get("name") or "")
                if not name or name.lower() in ("system idle process", "system"):
                    continue
                items.append({"pid": int(proc.info["pid"]), "name": name, "memoryMB": rss_mb})
            except Exception:
                continue
        items.sort(key=lambda x: x["memoryMB"], reverse=True)
    except Exception:
        pass
    return items[: max(1, limit)]


def set_brightness_safe(percent: int) -> str:
    """Adjust laptop display brightness via `screen-brightness-control`, with WMI fallback."""
    val = max(0, min(100, int(percent)))
    try:
        import screen_brightness_control as sbc

        sbc.set_brightness(val)
        return f"Display brightness set to {val}%."
    except Exception:
        pass
    return system_tools.set_brightness(val)


def mouse_position() -> dict[str, int]:
    _enable_dpi_awareness()
    pg = _load_pyautogui()
    pos = pg.position()
    return {"x": int(pos.x), "y": int(pos.y)}


def mouse_action(
    action: str,
    x: int | None = None,
    y: int | None = None,
    button: str = "left",
    scroll_amount: int = 0,
    to_x: int | None = None,
    to_y: int | None = None,
) -> str:
    """DPI-aware mouse control preserving PyAutoGUI fail-safe (Method 3 visual fallback)."""
    _enable_dpi_awareness()
    pg = _load_pyautogui()
    act = (action or "").strip().lower()
    btn = button if button in ("left", "right", "middle") else "left"

    if act == "move":
        if x is None or y is None:
            raise MitraProblem("move requires x and y coordinates.")
        pg.moveTo(int(x), int(y), duration=0.12)
        return f"Moved cursor to ({int(x)}, {int(y)})."
    if act == "click":
        if x is not None and y is not None:
            pg.click(int(x), int(y), button=btn)
            return f"Clicked {btn} at ({int(x)}, {int(y)})."
        pg.click(button=btn)
        return f"Clicked {btn} at current position."
    if act == "right_click":
        if x is not None and y is not None:
            pg.rightClick(int(x), int(y))
            return f"Right-clicked at ({int(x)}, {int(y)})."
        pg.rightClick()
        return "Right-clicked at current position."
    if act == "double_click":
        if x is not None and y is not None:
            pg.doubleClick(int(x), int(y), button=btn)
            return f"Double-clicked at ({int(x)}, {int(y)})."
        pg.doubleClick(button=btn)
        return "Double-clicked at current position."
    if act == "drag":
        if x is None or y is None or to_x is None or to_y is None:
            raise MitraProblem("drag requires x, y, to_x, and to_y coordinates.")
        pg.moveTo(int(x), int(y), duration=0.08)
        pg.dragTo(int(to_x), int(to_y), duration=0.25, button=btn)
        return f"Dragged from ({int(x)}, {int(y)}) to ({int(to_x)}, {int(to_y)})."
    if act == "scroll":
        amt = int(scroll_amount or -300)
        pg.scroll(amt, x=int(x) if x is not None else None, y=int(y) if y is not None else None)
        return f"Scrolled vertically by {amt}."
    if act == "hscroll":
        amt = int(scroll_amount or 300)
        pg.hscroll(amt, x=int(x) if x is not None else None, y=int(y) if y is not None else None)
        return f"Scrolled horizontally by {amt}."
    if act == "position":
        pos = pg.position()
        return f"Cursor position: ({int(pos.x)}, {int(pos.y)})."
    raise MitraProblem(f"Unsupported mouse action: {action}")


def type_text_unicode(text: str, press_enter: bool = False) -> str:
    """Type Unicode/Telugu or ASCII text reliably without logging clipboard contents."""
    payload = str(text or "")
    if not payload:
        raise MitraProblem("Nothing to type.")
    pg = _load_pyautogui()
    is_ascii = all(ord(ch) < 128 for ch in payload)
    if is_ascii and len(payload) <= 200:
        pg.write(payload, interval=0.01)
    else:
        # Unicode/Telugu path: temporary clipboard paste restoring previous text cleanly
        import pyperclip

        prev = ""
        try:
            prev = pyperclip.paste()
        except Exception:
            prev = ""
        try:
            pyperclip.copy(payload)
            time.sleep(0.05)
            pg.hotkey("ctrl", "v")
            time.sleep(0.08)
        finally:
            try:
                pyperclip.copy(prev)
            except Exception:
                pass
    if press_enter:
        pg.press("enter")
    # Never echo full sensitive text into logs
    return f"Typed {len(payload)} character(s)" + (" and pressed Enter." if press_enter else ".")


def press_shortcut(shortcut: str) -> str:
    """Send a named shortcut (e.g. copy, paste, select_all) or combo like 'ctrl+shift+s'."""
    raw = clean(shortcut).lower().replace(" ", "_")
    pg = _load_pyautogui()
    if raw in _SHORTCUT_MAP:
        keys = _SHORTCUT_MAP[raw]
    else:
        keys = tuple(k.strip() for k in raw.replace("-", "+").split("+") if k.strip())
    if not keys:
        raise MitraProblem("Empty keyboard shortcut.")
    if len(keys) == 1:
        pg.press(keys[0])
    else:
        pg.hotkey(*keys)
    return f"Sent shortcut: {'+'.join(keys)}"


def move_window(app_title: str, x: int, y: int, width: int | None = None, height: int | None = None) -> str:
    """Move (and optionally resize) a window using pywinauto/Win32 (Method 2)."""
    try:
        from pywinauto import Desktop

        win = Desktop(backend="uia").window(title_re=f".*{app_title}.*", found_index=0)
        if not win.exists(timeout=1.5):
            raise MitraProblem(f"Window matching '{app_title}' was not found.")
        hwnd = win.handle
        if width and height:
            ctypes.windll.user32.MoveWindow(hwnd, int(x), int(y), int(width), int(height), True)
        else:
            rect = win.rectangle()
            w = rect.width()
            h = rect.height()
            ctypes.windll.user32.MoveWindow(hwnd, int(x), int(y), int(w), int(h), True)
        return f"Moved window '{app_title}' to ({int(x)}, {int(y)})."
    except MitraProblem:
        raise
    except Exception as exc:
        raise MitraProblem(f"Could not move window '{app_title}': {exc}") from exc


def lock_computer() -> str:
    """Lock the current Windows workstation via documented LockWorkStation API."""
    if os.name != "nt":
        raise MitraProblem("Lock computer is only supported on Windows.")
    ok = ctypes.windll.user32.LockWorkStation()
    if not ok:
        raise MitraProblem("Windows LockWorkStation failed.")
    return "Locked your Windows PC."


def power_action(action: str) -> str:
    """Sleep, restart, or shutdown Windows. Caller MUST enforce Level 2 confirmation."""
    if os.name != "nt":
        raise MitraProblem("Power actions are only supported on Windows.")
    act = (action or "").strip().lower()
    if act == "sleep":
        ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
        return "Putting computer to sleep."
    if act == "restart":
        subprocess.Popen(["shutdown", "/r", "/t", "5", "/c", "MITRA 7 user-approved restart"], shell=False)
        return "Restarting Windows in 5 seconds (run `shutdown /a` to abort)."
    if act == "shutdown":
        subprocess.Popen(["shutdown", "/s", "/t", "5", "/c", "MITRA 7 user-approved shutdown"], shell=False)
        return "Shutting down Windows in 5 seconds (run `shutdown /a` to abort)."
    raise MitraProblem(f"Unsupported power action: {action}")


def find_large_files(folder: Path, min_mb: float = 50.0, limit: int = 20) -> list[dict[str, Any]]:
    """List files larger than `min_mb` inside a trusted folder."""
    if not folder.exists() or not folder.is_dir():
        raise MitraProblem(f"Folder not found: {folder}")
    cutoff = max(0.0, float(min_mb)) * 1024 * 1024
    found: list[dict[str, Any]] = []
    for p in folder.rglob("*"):
        try:
            if not p.is_file():
                continue
            sz = p.stat().st_size
            if sz >= cutoff:
                found.append({"path": str(p), "sizeMB": round(sz / (1024 * 1024), 2)})
        except OSError:
            continue
    found.sort(key=lambda x: x["sizeMB"], reverse=True)
    return found[: max(1, limit)]


def find_duplicate_candidates(folder: Path, limit_groups: int = 15, max_files: int = 1000) -> list[dict[str, Any]]:
    """Identify duplicate-file candidates by size then SHA-256 (read-only, never deletes)."""
    if not folder.exists() or not folder.is_dir():
        raise MitraProblem(f"Folder not found: {folder}")
    by_size: dict[int, list[Path]] = defaultdict(list)
    seen = 0
    for p in folder.rglob("*"):
        if seen >= max_files:
            break
        try:
            if p.is_file():
                sz = p.stat().st_size
                if sz > 0:
                    by_size[sz].append(p)
                    seen += 1
        except OSError:
            continue
    groups: list[dict[str, Any]] = []
    for sz, paths in by_size.items():
        if len(paths) < 2:
            continue
        by_hash: dict[str, list[str]] = defaultdict(list)
        for p in paths:
            try:
                h = hashlib.sha256()
                with p.open("rb") as fh:
                    for chunk in iter(lambda: fh.read(65536), b""):
                        h.update(chunk)
                by_hash[h.hexdigest()].append(str(p))
            except OSError:
                continue
        for digest, dup_paths in by_hash.items():
            if len(dup_paths) >= 2:
                groups.append({"sha256": digest[:16], "sizeBytes": sz, "files": dup_paths})
                if len(groups) >= limit_groups:
                    return groups
    return groups


def capabilities_snapshot() -> dict[str, Any]:
    """Quick readiness summary for MITRA 7 Settings / Diagnostics / doctor.py."""
    has_pg = False
    has_pyperclip = False
    has_pycaw = False
    has_sbc = False
    has_send2trash = False
    has_mss = False
    for name in ("pyautogui", "pyperclip", "pycaw", "screen_brightness_control", "send2trash", "mss"):
        try:
            __import__(name)
            if name == "pyautogui":
                has_pg = True
            elif name == "pyperclip":
                has_pyperclip = True
            elif name == "pycaw":
                has_pycaw = True
            elif name == "screen_brightness_control":
                has_sbc = True
            elif name == "send2trash":
                has_send2trash = True
            elif name == "mss":
                has_mss = True
        except Exception:
            pass
    return {
        "directOsApi": os.name == "nt",
        "semanticUia": uia_tools.is_available(),
        "pyautogui": has_pg,
        "pyperclip": has_pyperclip,
        "pycaw": has_pycaw,
        "brightnessControl": has_sbc,
        "send2trash": has_send2trash,
        "mss": has_mss,
        "display": get_display_info(),
        "network": network_status(),
    }
