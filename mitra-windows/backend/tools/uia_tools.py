"""Windows UI Automation (pywinauto / Win32 UIA) tools including navigateMenu parity."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
from typing import Any

from ..core import MitraProblem, clean


def _get_desktop_window(app_hint: str | None = None):
    from pywinauto import Desktop

    desk = Desktop(backend="uia")
    if app_hint:
        needle = clean(app_hint).lower()
        for win in desk.windows():
            try:
                title = (win.window_text() or "").strip()
                if title and needle in title.lower() and "mitra" not in title.lower():
                    return win
            except Exception:
                continue
        raise MitraProblem(f"No open UIA window matching '{app_hint}'.")

    # Active foreground external window
    if os.name == "nt":
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if hwnd:
            try:
                return desk.window(handle=hwnd).wrapper_object()
            except Exception:
                pass
    wins = desk.windows()
    for w in wins:
        try:
            t = (w.window_text() or "").strip()
            if t and "mitra" not in t.lower():
                return w
        except Exception:
            continue
    raise MitraProblem("No accessible foreground window found.")


def inspect_active_ui(app_hint: str | None = None, max_items: int = 40) -> list[dict[str, Any]]:
    """Return a concise summary of interactive UI controls in the target window."""
    try:
        win = _get_desktop_window(app_hint)
        out: list[dict[str, Any]] = []
        for elem in win.descendants()[:250]:
            try:
                info = elem.element_info
                ctype = info.control_type or ""
                name = (info.name or "").strip()
                if not name:
                    continue
                if ctype in ("Button", "MenuItem", "TabItem", "Edit", "Hyperlink", "CheckBox", "ComboBox", "ListItem"):
                    out.append({"type": ctype, "name": name[:80]})
                    if len(out) >= max_items:
                        break
            except Exception:
                continue
        return out
    except MitraProblem:
        raise
    except Exception as exc:
        raise MitraProblem(f"UI inspection failed: {exc}")


def click_control(control_name: str, app_hint: str | None = None) -> str:
    win = _get_desktop_window(app_hint)
    target = clean(control_name).lower()
    for elem in win.descendants()[:300]:
        try:
            name = (elem.element_info.name or "").strip()
            if name and target == name.lower():
                elem.invoke() if hasattr(elem, "invoke") else elem.click_input()
                return f"Clicked '{name}'."
        except Exception:
            continue
    for elem in win.descendants()[:300]:
        try:
            name = (elem.element_info.name or "").strip()
            if name and target in name.lower():
                elem.click_input()
                return f"Clicked '{name}'."
        except Exception:
            continue
    raise MitraProblem(f"Control '{control_name}' not found.")


def type_text_active(text: str, press_enter: bool = False) -> str:
    from pywinauto.keyboard import send_keys

    safe = str(text or "").replace("{", "{{").replace("}", "}}")
    send_keys(safe, with_spaces=True, pause=0.01)
    if press_enter:
        send_keys("{ENTER}")
    return f"Typed {len(text)} character(s) into active window."


def navigate_menu(menu_path: list[str], app_hint: str | None = None) -> str:
    """Navigate a desktop application's menu path (e.g. ['File', 'New Tab']) using UIA."""
    if not menu_path:
        # List top-level menus
        win = _get_desktop_window(app_hint)
        menus = []
        for elem in win.descendants()[:180]:
            try:
                if elem.element_info.control_type == "MenuItem":
                    name = (elem.element_info.name or "").strip()
                    if name and name not in menus:
                        menus.append(name)
                        if len(menus) >= 20:
                            break
            except Exception:
                continue
        return "Available menus: " + (", ".join(menus) if menus else "(none exposed via UIA)")

    win = _get_desktop_window(app_hint)
    try:
        win.set_focus()
    except Exception:
        pass
    try:
        expr = "->".join(clean(p) for p in menu_path if clean(p))
        win.menu_select(expr)
        return f"Navigated menu: {expr}"
    except Exception:
        # Fallback: sequential UIA click on each menu item
        for step in menu_path:
            click_control(step, app_hint=app_hint)
        return "Navigated menu: " + " > ".join(menu_path)


def window_action(action: str, app_hint: str | None = None) -> str:
    """Minimize, maximize, restore, or snap active/target window."""
    if os.name != "nt":
        raise MitraProblem("Window control requires Windows.")
    user32 = ctypes.windll.user32
    hwnd = 0
    if app_hint:
        needle = clean(app_hint).lower()
        found: list[int] = []
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def cb(h: int, _lp: int) -> bool:
            if not user32.IsWindowVisible(h):
                return True
            ln = user32.GetWindowTextLengthW(h)
            if ln > 0:
                buf = ctypes.create_unicode_buffer(ln + 1)
                user32.GetWindowTextW(h, buf, ln + 1)
                if needle in buf.value.lower() and "mitra" not in buf.value.lower():
                    found.append(h)
            return True

        user32.EnumWindows(WNDENUMPROC(cb), 0)
        if found:
            hwnd = found[0]
    if not hwnd:
        hwnd = user32.GetForegroundWindow()
    if not hwnd:
        raise MitraProblem("No target window found.")

    act = (action or "").strip().lower()
    if act == "minimize":
        user32.ShowWindow(hwnd, 6)
    elif act == "maximize":
        user32.ShowWindow(hwnd, 3)
    elif act == "restore":
        user32.ShowWindow(hwnd, 9)
    elif act in ("snap_left", "snap_right"):
        sw = user32.GetSystemMetrics(0)
        sh = user32.GetSystemMetrics(1) - 44
        x = 0 if act == "snap_left" else sw // 2
        user32.ShowWindow(hwnd, 9)
        user32.MoveWindow(hwnd, x, 0, sw // 2, sh, True)
    else:
        raise MitraProblem(f"Unsupported window action: {action}")
    return f"Applied '{act}' to window."
