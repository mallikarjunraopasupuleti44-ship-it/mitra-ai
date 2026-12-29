"""SQLite local store mirroring memory/Store.swift schema and security guards."""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .core import MitraProblem, app_data_dir, clean, matches, words

_BLOCKED_CONTENT_RE = (
    r"(?i)password|passphrase|passwd|secret|credential|token|api[ _-]?key|"
    r"private key|bearer |\bpin\b|\botp\b|sk-|ghp_|[A-Za-z0-9_+=-]{32,}|\d{9,}"
)
_BLOCKED_PATH_RE = (
    r"(?i)password|passphrase|passwd|secret|credential|token|api[ _-]?key|"
    r"private key|sk-|ghp_|\.pem$|\.p12$|\.key$|\.env$"
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _now_human() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Store:
    def __init__(self, directory: Path | None = None):
        self.directory = Path(directory) if directory else app_data_dir()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.db_path = self.directory / "local.sqlite"
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA secure_delete=ON")
            self._conn.execute("CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, text TEXT NOT NULL)")
            self._conn.execute("CREATE TABLE IF NOT EXISTS actions(id INTEGER PRIMARY KEY, text TEXT NOT NULL)")
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS projects("
                "id INTEGER PRIMARY KEY, alias TEXT NOT NULL UNIQUE, path TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS aliases("
                "id INTEGER PRIMARY KEY, phrase TEXT NOT NULL UNIQUE, command TEXT NOT NULL, "
                "language TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS preferences("
                "key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS task_context("
                "id INTEGER PRIMARY KEY, intent TEXT NOT NULL, target TEXT NOT NULL, "
                "status TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS learning_progress("
                "topic TEXT PRIMARY KEY, step_index INTEGER NOT NULL, completed INTEGER NOT NULL, updated_at TEXT NOT NULL)"
            )
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS reminders("
                "id INTEGER PRIMARY KEY, title TEXT NOT NULL, due_iso TEXT NOT NULL, "
                "delivered INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)"
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def allowed(text: str) -> bool:
        trimmed = clean(text)
        return (
            bool(trimmed)
            and len(trimmed) <= 500
            and "\0" not in trimmed
            and not matches(trimmed, _BLOCKED_CONTENT_RE)
        )

    @staticmethod
    def allowed_path(path: str) -> bool:
        trimmed = clean(path)
        return (
            bool(trimmed)
            and len(trimmed) <= 500
            and "\0" not in trimmed
            and not matches(trimmed, _BLOCKED_PATH_RE)
        )

    # MARK: - Notes & Audit
    def save_note(self, text: str, note_id: int | None = None) -> None:
        trimmed = clean(text)
        if not self.allowed(trimmed):
            raise MitraProblem("Use a short preference or goal. Credentials and long identifiers are blocked.")
        with self._lock:
            if note_id is not None:
                self._conn.execute("UPDATE notes SET text=? WHERE id=?", (trimmed, int(note_id)))
            else:
                self._conn.execute("INSERT INTO notes(text) VALUES(?)", (trimmed,))
            self._conn.commit()

    def forget_note(self, note_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM notes WHERE id=?", (int(note_id),))
            self._conn.commit()

    def notes(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT id, text FROM notes ORDER BY id DESC").fetchall()
            return [{"id": r["id"], "text": r["text"]} for r in rows]

    def audit(self, event: str) -> None:
        with self._lock:
            self._conn.execute("INSERT INTO actions(text) VALUES(?)", (f"{_now_human()}  {event}",))
            self._conn.commit()

    def history(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT id, text FROM actions ORDER BY id DESC LIMIT 100").fetchall()
            return [{"id": r["id"], "text": r["text"]} for r in rows]

    def clear_audit(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM actions")
            self._conn.commit()

    # MARK: - Projects
    @staticmethod
    def resolve_safe_directory(raw_path: str) -> Path | None:
        expanded = clean(raw_path).strip('"').strip("'")
        if not expanded:
            return None
        home = Path.home().resolve()
        if expanded.startswith("~/") or expanded.startswith("~\\"):
            candidate = home / expanded[2:]
        else:
            p = Path(expanded)
            candidate = p if p.is_absolute() else home / expanded
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            return None
        if not resolved.is_dir():
            return None
        try:
            resolved.relative_to(home)
        except ValueError:
            return None
        return resolved

    def save_project(self, alias: str, path: str) -> None:
        clean_alias = words(alias)
        if not clean_alias or not self.allowed(clean_alias) or not self.allowed_path(path):
            raise MitraProblem("Invalid project alias or path.")
        resolved = str(Path(path).resolve())
        with self._lock:
            self._conn.execute(
                "INSERT INTO projects(alias, path, updated_at) VALUES(?, ?, ?) "
                "ON CONFLICT(alias) DO UPDATE SET path=excluded.path, updated_at=excluded.updated_at",
                (clean_alias, resolved, _now_iso()),
            )
            self._conn.commit()

    def project(self, alias: str) -> dict[str, Any] | None:
        key = words(alias)
        with self._lock:
            row = self._conn.execute(
                "SELECT id, alias, path, updated_at FROM projects WHERE alias=? LIMIT 1", (key,)
            ).fetchone()
            return dict(row) if row else None

    def projects(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, alias, path, updated_at FROM projects ORDER BY updated_at DESC"
            ).fetchall()
            return [
                {"id": r["id"], "alias": r["alias"], "path": r["path"], "updatedAt": r["updated_at"]}
                for r in rows
            ]

    def delete_project(self, project_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM projects WHERE id=?", (int(project_id),))
            self._conn.commit()

    # MARK: - Custom Command Aliases
    def save_alias(self, phrase: str, command: str, language: str = "mixed") -> None:
        clean_phrase = words(phrase)
        clean_cmd = clean(command)
        if not clean_phrase or not self.allowed(clean_phrase) or not self.allowed(clean_cmd):
            raise MitraProblem("Use a safe, non-sensitive command shortcut.")
        with self._lock:
            self._conn.execute(
                "INSERT INTO aliases(phrase, command, language, updated_at) VALUES(?, ?, ?, ?) "
                "ON CONFLICT(phrase) DO UPDATE SET command=excluded.command, "
                "language=excluded.language, updated_at=excluded.updated_at",
                (clean_phrase, clean_cmd, language, _now_iso()),
            )
            self._conn.commit()

    def aliases(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, phrase, command, language FROM aliases ORDER BY id DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def resolve_alias(self, normalized_input: str) -> dict[str, Any] | None:
        key = words(normalized_input)
        for alias in self.aliases():
            if alias["phrase"] == key:
                return alias
        return None

    def delete_alias(self, alias_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM aliases WHERE id=?", (int(alias_id),))
            self._conn.commit()

    # MARK: - Preferences
    def set_preference(self, key: str, value: str) -> None:
        value_ok = self.allowed_path(value) if key == "active_project" else (value == "" or self.allowed(value))
        if not self.allowed(key) or not value_ok:
            raise MitraProblem("Preference contains blocked content.")
        with self._lock:
            self._conn.execute(
                "INSERT INTO preferences(key, value, updated_at) VALUES(?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (key, value, _now_iso()),
            )
            self._conn.commit()

    def preference(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM preferences WHERE key=? LIMIT 1", (key,)).fetchone()
            return row["value"] if row else None

    def all_preferences(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM preferences").fetchall()
            return {r["key"]: r["value"] for r in rows}

    # MARK: - Persistent Task Context
    def record_task_context(self, intent: str, target: str, status: str, detail: str) -> None:
        if not self.allowed(intent) or not self.allowed(detail if detail else "ok"):
            return
        with self._lock:
            self._conn.execute(
                "INSERT INTO task_context(intent, target, status, detail, created_at) VALUES(?, ?, ?, ?, ?)",
                (intent, target, status, (detail or "")[:400], _now_iso()),
            )
            self._conn.execute(
                "DELETE FROM task_context WHERE id NOT IN "
                "(SELECT id FROM task_context ORDER BY id DESC LIMIT 40)"
            )
            self._conn.commit()

    def recent_task_context(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, intent, target, status, detail, created_at FROM task_context "
                "ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "intent": r["intent"],
                    "target": r["target"],
                    "status": r["status"],
                    "detail": r["detail"],
                    "createdAt": r["created_at"],
                }
                for r in rows
            ]

    def clear_task_context(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM task_context")
            self._conn.commit()

    # MARK: - Learning Progress
    def save_learning_progress(self, topic: str, step_index: int, completed: bool) -> None:
        key = words(topic)
        if not key or not self.allowed(key):
            return
        with self._lock:
            self._conn.execute(
                "INSERT INTO learning_progress(topic, step_index, completed, updated_at) VALUES(?, ?, ?, ?) "
                "ON CONFLICT(topic) DO UPDATE SET step_index=excluded.step_index, "
                "completed=excluded.completed, updated_at=excluded.updated_at",
                (key, int(step_index), 1 if completed else 0, _now_iso()),
            )
            self._conn.commit()

    def learning_progress(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT topic, step_index, completed, updated_at FROM learning_progress ORDER BY updated_at DESC"
            ).fetchall()
            return [
                {
                    "topic": r["topic"],
                    "stepIndex": r["step_index"],
                    "completed": r["completed"] == 1,
                    "updatedAt": r["updated_at"],
                }
                for r in rows
            ]

    def reset_learning_progress(self, topic: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM learning_progress WHERE topic=?", (words(topic),))
            self._conn.commit()

    # MARK: - Reminders (Windows local schedule)
    def save_reminder(self, title: str, due_iso: str) -> dict[str, Any]:
        clean_title = clean(title)
        if not self.allowed(clean_title):
            raise MitraProblem("Use a short, non-sensitive reminder title.")
        now = _now_iso()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO reminders(title, due_iso, delivered, created_at) VALUES(?, ?, 0, ?)",
                (clean_title, due_iso, now),
            )
            self._conn.commit()
            return {"id": cur.lastrowid, "title": clean_title, "dueIso": due_iso, "delivered": False, "createdAt": now}

    def reminders(self, include_delivered: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT id, title, due_iso, delivered, created_at FROM reminders "
        if not include_delivered:
            sql += "WHERE delivered=0 "
        sql += "ORDER BY due_iso ASC"
        with self._lock:
            rows = self._conn.execute(sql).fetchall()
            return [
                {
                    "id": r["id"],
                    "title": r["title"],
                    "dueIso": r["due_iso"],
                    "delivered": r["delivered"] == 1,
                    "createdAt": r["created_at"],
                }
                for r in rows
            ]

    def mark_reminder_delivered(self, reminder_id: int) -> None:
        with self._lock:
            self._conn.execute("UPDATE reminders SET delivered=1 WHERE id=?", (int(reminder_id),))
            self._conn.commit()

    def delete_reminder(self, reminder_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM reminders WHERE id=?", (int(reminder_id),))
            self._conn.commit()

    # MARK: - Export
    def export_snapshot(self) -> dict[str, Any]:
        return {
            "notes": [n["text"] for n in self.notes()],
            "projects": [{"alias": p["alias"], "path": p["path"]} for p in self.projects()],
            "aliases": [
                {"phrase": a["phrase"], "command": a["command"], "language": a["language"]}
                for a in self.aliases()
            ],
            "preferences": self.all_preferences(),
            "learningProgress": [
                {"topic": l["topic"], "step": l["stepIndex"], "completed": l["completed"]}
                for l in self.learning_progress()
            ],
            "reminders": self.reminders(),
        }
