"""Adaptive Personalization & Feedback Engine for MITRA 7.

Learns safely without retraining weights or creating silent permanent routines:
- Tracks explicit user corrections and repeated task/app/project usage counts.
- Proposes inferred preferences with confidence levels (`confirmed=False`).
- Only promotes an inference to confirmed memory after explicit user approval.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from typing import Any

from .contracts import MemoryCategory
from .core import clean, words
from .semantic_memory import SemanticMemory
from .store import Store


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class FeedbackEngine:
    def __init__(self, store: Store, memory: SemanticMemory) -> None:
        self.store = store
        self.memory = memory
        self._lock = threading.RLock()
        self._init_schema()

    def _init_schema(self) -> None:
        with self.store._lock:
            self.store._conn.execute(
                "CREATE TABLE IF NOT EXISTS feedback_events("
                "id INTEGER PRIMARY KEY, kind TEXT NOT NULL, subject TEXT NOT NULL, "
                "detail TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            self.store._conn.commit()

    def record_usage(self, kind: str, target: str) -> dict[str, Any] | None:
        """Record repeated usage of a project/app/alias; suggest (never force) a preference at threshold."""
        subj = words(target)
        if not subj or not Store.allowed(subj):
            return None
        with self.store._lock:
            self.store._conn.execute(
                "INSERT INTO feedback_events(kind, subject, detail, created_at) VALUES(?, ?, '', ?)",
                (kind, subj, _now_iso()),
            )
            cnt = int(
                self.store._conn.execute(
                    "SELECT COUNT(*) AS c FROM feedback_events WHERE kind=? AND subject=?",
                    (kind, subj),
                ).fetchone()["c"]
            )
            self.store._conn.commit()

        if cnt >= 5 and kind in ("project_open", "app_open"):
            label = f"Frequently used {kind.replace('_', ' ')}: {clean(target)}"
            conf = min(0.92, 0.50 + 0.06 * cnt)
            rec = self.memory.remember(
                content=label,
                category=MemoryCategory.ROUTINE.value if kind == "project_open" else MemoryCategory.PROCEDURAL.value,
                source="feedback_inference",
                confidence=conf,
                confirmed=False,  # Inference stays unconfirmed until user approves!
            )
            return rec
        return None

    def record_correction(self, original_input: str, corrected_action: str, note: str = "") -> dict[str, Any]:
        orig = clean(original_input)[:200]
        corr = clean(corrected_action)[:200]
        if not Store.allowed(orig) or not Store.allowed(corr):
            return {"ok": False, "reason": "Correction contains blocked content."}
        with self.store._lock:
            self.store._conn.execute(
                "INSERT INTO feedback_events(kind, subject, detail, created_at) VALUES('correction', ?, ?, ?)",
                (orig, json.dumps({"corrected": corr, "note": clean(note)[:200]}), _now_iso()),
            )
            self.store._conn.commit()
        rec = self.memory.remember(
            content=f"Correction: when saying '{orig}', prefer '{corr}'",
            category=MemoryCategory.PROCEDURAL.value,
            source="user_correction",
            confidence=0.95,
            confirmed=True,
        )
        return {"ok": True, "memory": rec}

    def suggested_preferences(self) -> list[dict[str, Any]]:
        """Return unconfirmed inferred preferences pending user approval."""
        return [m for m in self.memory.list_all() if not m["confirmed"]]

    def approve_inference(self, memory_id: int) -> dict[str, Any]:
        return self.memory.update(memory_id, confirmed=True, confidence=1.0)

    def dismiss_inference(self, memory_id: int) -> bool:
        return self.memory.delete(memory_id)

    def recent_events(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT id, kind, subject, detail, created_at FROM feedback_events ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [dict(r) for r in rows]
