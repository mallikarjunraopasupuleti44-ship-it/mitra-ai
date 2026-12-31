"""SQLite local store mirroring memory/Store.swift schema and security guards."""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .core import MitraProblem, app_data_dir, clean, matches, words
from .security_engine import redact_secrets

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
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS tasks("
                "id INTEGER PRIMARY KEY, title TEXT NOT NULL, goal TEXT NOT NULL, "
                "status TEXT NOT NULL, schedule_cron TEXT NOT NULL DEFAULT '', "
                "steps_json TEXT NOT NULL DEFAULT '[]', result_summary TEXT NOT NULL DEFAULT '', "
                "created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS task_steps("
                "id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL, step_index INTEGER NOT NULL, "
                "title TEXT NOT NULL, tool_name TEXT NOT NULL DEFAULT '', args_json TEXT NOT NULL DEFAULT '{}', "
                "risk TEXT NOT NULL DEFAULT 'low', status TEXT NOT NULL DEFAULT 'pending', "
                "output TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL, "
                "FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE)"
            )
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations("
                "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
            )
            self._run_migrations()
            self._conn.commit()

    def _run_migrations(self) -> None:
        """Non-destructive SQLite schema migrations preserving all MITRA 6 user data."""
        applied = {r["version"] for r in self._conn.execute("SELECT version FROM schema_migrations").fetchall()}
        if 1 not in applied:
            self._conn.execute(
                "INSERT INTO schema_migrations(version, name, applied_at) VALUES(1, 'mitra7_baseline', ?)",
                (_now_iso(),),
            )
        if 2 not in applied:
            cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(tasks)").fetchall()}
            for col_name, col_def in (
                ("plan_version", "INTEGER NOT NULL DEFAULT 1"),
                ("retry_count", "INTEGER NOT NULL DEFAULT 0"),
                ("checkpoint_step", "INTEGER NOT NULL DEFAULT 0"),
                ("verification_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("lifecycle", "TEXT NOT NULL DEFAULT 'PENDING'"),
            ):
                if col_name not in cols:
                    self._conn.execute(f"ALTER TABLE tasks ADD COLUMN {col_name} {col_def}")
            self._conn.execute(
                "INSERT INTO schema_migrations(version, name, applied_at) VALUES(2, 'mitra7_task_checkpoints', ?)",
                (_now_iso(),),
            )

    def schema_version(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
            return int(row["v"]) if row and row["v"] is not None else 0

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
        safe_event = redact_secrets(str(event or ""))
        with self._lock:
            self._conn.execute("INSERT INTO actions(text) VALUES(?)", (f"{_now_human()}  {safe_event}",))
            # Retention guard (keep newest 500 audit records)
            self._conn.execute(
                "DELETE FROM actions WHERE id NOT IN (SELECT id FROM actions ORDER BY id DESC LIMIT 500)"
            )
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

    # MARK: - Autonomous Task Queue & Steps
    def create_task(self, title: str, goal: str, schedule_cron: str = "", status: str = "queued") -> dict[str, Any]:
        clean_title = clean(title)[:120]
        clean_goal = clean(goal)[:1000]
        if not clean_title or not clean_goal:
            raise MitraProblem("Task title and goal are required.")
        if not self.allowed(clean_title) or not self.allowed(clean_goal[:450]):
            raise MitraProblem("Task description contains blocked sensitive content.")
        now = _now_iso()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO tasks(title, goal, status, schedule_cron, steps_json, result_summary, created_at, updated_at) "
                "VALUES(?, ?, ?, ?, '[]', '', ?, ?)",
                (clean_title, clean_goal, status, clean(schedule_cron), now, now),
            )
            self._conn.commit()
            return self.get_task(cur.lastrowid)  # type: ignore[return-value]

    def get_task(self, task_id: int) -> dict[str, Any] | None:
        import json as _json

        with self._lock:
            row = self._conn.execute(
                "SELECT id, title, goal, status, schedule_cron, steps_json, result_summary, created_at, updated_at "
                "FROM tasks WHERE id=? LIMIT 1",
                (int(task_id),),
            ).fetchone()
            if not row:
                return None
            step_rows = self._conn.execute(
                "SELECT id, task_id, step_index, title, tool_name, args_json, risk, status, output, updated_at "
                "FROM task_steps WHERE task_id=? ORDER BY step_index ASC",
                (int(task_id),),
            ).fetchall()
            try:
                steps_raw = _json.loads(row["steps_json"] or "[]")
            except Exception:
                steps_raw = []
            return {
                "id": row["id"],
                "title": row["title"],
                "goal": row["goal"],
                "status": row["status"],
                "scheduleCron": row["schedule_cron"],
                "steps": [
                    {
                        "id": s["id"],
                        "stepIndex": s["step_index"],
                        "title": s["title"],
                        "toolName": s["tool_name"],
                        "args": _json.loads(s["args_json"] or "{}"),
                        "risk": s["risk"],
                        "status": s["status"],
                        "output": s["output"],
                        "updatedAt": s["updated_at"],
                    }
                    for s in step_rows
                ] or steps_raw,
                "resultSummary": row["result_summary"],
                "createdAt": row["created_at"],
                "updatedAt": row["updated_at"],
            }

    def list_tasks(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            ids = [
                r["id"]
                for r in self._conn.execute(
                    "SELECT id FROM tasks ORDER BY updated_at DESC, id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
            ]
        return [t for tid in ids if (t := self.get_task(tid)) is not None]

    def update_task(
        self,
        task_id: int,
        status: str | None = None,
        result_summary: str | None = None,
        steps: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        import json as _json

        now = _now_iso()
        with self._lock:
            if status is not None:
                self._conn.execute("UPDATE tasks SET status=?, updated_at=? WHERE id=?", (status, now, int(task_id)))
            if result_summary is not None:
                self._conn.execute(
                    "UPDATE tasks SET result_summary=?, updated_at=? WHERE id=?",
                    (str(result_summary)[:2000], now, int(task_id)),
                )
            if steps is not None:
                self._conn.execute(
                    "UPDATE tasks SET steps_json=?, updated_at=? WHERE id=?",
                    (_json.dumps(steps, ensure_ascii=False), now, int(task_id)),
                )
            self._conn.commit()
        return self.get_task(task_id)

    def upsert_task_step(
        self,
        task_id: int,
        step_index: int,
        title: str,
        tool_name: str = "",
        args: dict[str, Any] | None = None,
        risk: str = "low",
        status: str = "pending",
        output: str = "",
    ) -> None:
        import json as _json

        now = _now_iso()
        with self._lock:
            existing = self._conn.execute(
                "SELECT id FROM task_steps WHERE task_id=? AND step_index=? LIMIT 1",
                (int(task_id), int(step_index)),
            ).fetchone()
            args_s = _json.dumps(args or {}, ensure_ascii=False)
            if existing:
                self._conn.execute(
                    "UPDATE tasks SET title=?, tool_name=?, args_json=?, risk=?, status=?, output=?, updated_at=? WHERE id=?",
                    (title[:200], tool_name, redact_secrets(args_s), risk, status, redact_secrets(str(output))[:2000], now, existing["id"]),
                )
            else:
                self._conn.execute(
                    "INSERT INTO task_steps(task_id, step_index, title, tool_name, args_json, risk, status, output, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (int(task_id), int(step_index), title[:200], tool_name, redact_secrets(args_s), risk, status, redact_secrets(str(output))[:2000], now),
                )
            self._conn.execute("UPDATE tasks SET updated_at=? WHERE id=?", (now, int(task_id)))
            self._conn.commit()

    def delete_task(self, task_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM task_steps WHERE task_id=?", (int(task_id),))
            self._conn.execute("DELETE FROM tasks WHERE id=?", (int(task_id),))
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
            "tasks": self.list_tasks(25),
        }
