"""ContextEngine ported from core/ContextEngine.swift for Windows foreground window tracking."""
from __future__ import annotations

import os
from typing import Any

from .intent_engine import Intent
from .store import Store


def _get_foreground_window_title() -> str | None:
    if os.name != "nt":
        return None
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return None
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title or "MITRA" in title.upper():
            return None
        return title
    except Exception:
        return None


class ContextEngine:
    def __init__(self) -> None:
        self.frontmost_external_app: str | None = None
        self.last_opened_app: str | None = None
        self.last_folder: str | None = None
        self.last_contact: str | None = None
        self.last_command: str = ""
        self.last_result: str = ""
        self.last_error: str = ""
        self.active_lesson_topic: str | None = None
        self.active_lesson_step: int = 0
        self.recent_context: list[dict[str, Any]] = []
        self.refresh_frontmost()

    def refresh_frontmost(self) -> None:
        title = _get_foreground_window_title()
        if title:
            self.frontmost_external_app = title[:60]

    def load(self, store: Store | None) -> None:
        if not store:
            return
        self.recent_context = store.recent_task_context(10)
        if self.recent_context:
            latest = self.recent_context[0]
            self.last_command = latest["intent"]
            if latest["intent"].startswith("openApp") and latest["target"]:
                self.last_opened_app = latest["target"]
        progress = store.learning_progress()
        if progress:
            self.active_lesson_topic = progress[0]["topic"]
            self.active_lesson_step = progress[0]["stepIndex"]

    def record_execution(self, intent: str, target: str, status: str, detail: str, store: Store | None) -> None:
        self.last_command = intent
        if status == "error":
            self.last_error = detail
        else:
            self.last_result = detail
        if store:
            store.record_task_context(intent, target, status, detail)
            self.recent_context = store.recent_task_context(10)

    def resolve(self, intent: Intent, project_root: str | None, store: Store | None) -> Intent:
        if intent.kind == "closeApp" and not intent.data.get("name"):
            return Intent("closeApp", {"name": self.last_opened_app or self.frontmost_external_app})
        if intent.kind == "switchWindow" and not intent.data.get("name"):
            return Intent("switchWindow", {"name": self.last_opened_app or self.frontmost_external_app})
        if intent.kind == "openFolder":
            key = intent.data.get("target", "")
            standard = {"downloads", "documents", "desktop", "applications", "home", "project"}
            if key == "project":
                if project_root:
                    return Intent("openFolder", {"target": project_root})
                if store:
                    saved = store.project("main project") or (store.projects()[0] if store.projects() else None)
                    if saved:
                        return Intent("openFolder", {"target": saved["path"]})
            elif key not in standard and store:
                saved = store.project(key)
                if saved:
                    return Intent("openFolder", {"target": saved["path"]})
        return intent

    def clear_session(self) -> None:
        self.last_contact = None
        self.last_result = ""
        self.last_error = ""

    def snapshot(self) -> dict[str, Any]:
        self.refresh_frontmost()
        return {
            "frontmostExternalApp": self.frontmost_external_app,
            "lastOpenedApp": self.last_opened_app,
            "lastFolder": self.last_folder,
            "lastContact": self.last_contact,
            "lastCommand": self.last_command,
            "lastResult": self.last_result,
            "lastError": self.last_error,
            "activeLessonTopic": self.active_lesson_topic,
            "activeLessonStep": self.active_lesson_step,
            "recentContext": self.recent_context,
        }
