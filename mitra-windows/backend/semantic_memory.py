"""Persistent 6-category Semantic Long-Term Memory backed by the existing SQLite DB.

Features:
- Uses non-destructive SQLite migrations (`memories` + `memory_embeddings` tables).
- Supports all 6 categories:
  short_term | long_term_fact | preference | task_project | procedural | routine
- Embedding provider adapter:
  * Uses `intfloat/multilingual-e5-small` via sentence-transformers if installed locally.
  * Automatically falls back to an offline multilingual character/word n-gram hash vector
    index (zero external dependencies, zero cloud calls, supports Telugu + English Unicode!).
- Deduplication, keyword + cosine hybrid ranking, expiration, editing, deletion (removing
  derived embedding entries too), export, reset, and sensitive-data filtering.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import threading
from datetime import datetime, timezone
from typing import Any

from .contracts import MemoryCategory
from .core import MitraProblem, clean, words
from .security_engine import redact_secrets
from .store import Store

_HASH_DIM = 256
_E5_MODEL_ID = "intfloat/multilingual-e5-small"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return dot / (na * nb)


def _hash_ngram_embed(text: str, dim: int = _HASH_DIM) -> list[float]:
    """Deterministic multilingual character 3-gram + word hash embedding (pure Python, works offline for Telugu & English)."""
    vec = [0.0] * dim
    norm = words(text)
    if not norm:
        return vec
    tokens = norm.split()
    features: list[tuple[str, float]] = []
    for tok in tokens:
        features.append((f"w:{tok}", 2.0))
        padded = f"<{tok}>"
        if len(padded) >= 3:
            for i in range(len(padded) - 2):
                features.append((f"c:{padded[i:i+3]}", 0.6))
    for feat, weight in features:
        h = int.from_bytes(hashlib.blake2b(feat.encode("utf-8"), digest_size=4).digest(), "little")
        idx = h % dim
        sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
        vec[idx] += sign * weight
    mag = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / mag, 6) for v in vec]


class SemanticMemory:
    def __init__(self, store: Store) -> None:
        self.store = store
        self._lock = threading.RLock()
        self._st_model: Any = None
        self._embedding_model_id = "local-ngram-v1"
        self._init_schema()
        self._detect_optional_e5()

    def _init_schema(self) -> None:
        with self.store._lock:
            self.store._conn.execute(
                "CREATE TABLE IF NOT EXISTS memories("
                "id INTEGER PRIMARY KEY, "
                "content TEXT NOT NULL, "
                "category TEXT NOT NULL DEFAULT 'long_term_fact', "
                "source TEXT NOT NULL DEFAULT 'user', "
                "confidence REAL NOT NULL DEFAULT 1.0, "
                "sensitivity TEXT NOT NULL DEFAULT 'normal', "
                "expires_at TEXT NOT NULL DEFAULT '', "
                "confirmed INTEGER NOT NULL DEFAULT 1, "
                "embedding_model TEXT NOT NULL DEFAULT 'local-ngram-v1', "
                "created_at TEXT NOT NULL, "
                "updated_at TEXT NOT NULL)"
            )
            self.store._conn.execute(
                "CREATE TABLE IF NOT EXISTS memory_embeddings("
                "memory_id INTEGER PRIMARY KEY, "
                "model_id TEXT NOT NULL, "
                "vector_json TEXT NOT NULL, "
                "updated_at TEXT NOT NULL, "
                "FOREIGN KEY(memory_id) REFERENCES memories(id) ON DELETE CASCADE)"
            )
            self.store._conn.commit()
        self._sync_legacy_notes()

    def _detect_optional_e5(self) -> None:
        """Lazily use sentence-transformers E5 only when already installed locally."""
        try:
            import sentence_transformers  # noqa: F401

            self._embedding_model_id = _E5_MODEL_ID
        except Exception:
            self._embedding_model_id = "local-ngram-v1"

    def _embed(self, text: str, is_query: bool = False) -> tuple[list[float], str]:
        if self._embedding_model_id == _E5_MODEL_ID:
            try:
                if self._st_model is None:
                    from sentence_transformers import SentenceTransformer

                    self._st_model = SentenceTransformer(_E5_MODEL_ID, local_files_only=True)
                prefix = "query: " if is_query else "passage: "
                vec = self._st_model.encode(prefix + text, normalize_embeddings=True)
                return [float(x) for x in vec.tolist()], _E5_MODEL_ID
            except Exception:
                # Never stall or fail offline if weights aren't cached locally
                self._embedding_model_id = "local-ngram-v1"
        return _hash_ngram_embed(text), "local-ngram-v1"

    def _sync_legacy_notes(self) -> None:
        """One-time non-destructive mirror of existing MITRA 6 notes into memories table."""
        existing_texts = {r["content"].lower() for r in self.list_all(include_expired=True)}
        for note in self.store.notes():
            txt = clean(note.get("text", ""))
            if txt and txt.lower() not in existing_texts and Store.allowed(txt):
                self._insert_raw(
                    content=txt,
                    category=MemoryCategory.PREFERENCE.value if "prefer" in txt.lower() else MemoryCategory.LONG_TERM_FACT.value,
                    source="mitra6_migration",
                    confidence=1.0,
                    confirmed=True,
                )
                existing_texts.add(txt.lower())

    def _insert_raw(
        self,
        content: str,
        category: str,
        source: str,
        confidence: float,
        confirmed: bool,
        sensitivity: str = "normal",
        expires_at: str = "",
    ) -> dict[str, Any]:
        now = _now_iso()
        vec, model_id = self._embed(content, is_query=False)
        with self.store._lock:
            cur = self.store._conn.execute(
                "INSERT INTO memories(content, category, source, confidence, sensitivity, expires_at, confirmed, embedding_model, created_at, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (content, category, source, float(confidence), sensitivity, expires_at, 1 if confirmed else 0, model_id, now, now),
            )
            mid = int(cur.lastrowid)
            self.store._conn.execute(
                "INSERT OR REPLACE INTO memory_embeddings(memory_id, model_id, vector_json, updated_at) VALUES(?, ?, ?, ?)",
                (mid, model_id, json.dumps(vec), now),
            )
            self.store._conn.commit()
        return self.get(mid)  # type: ignore[return-value]

    def remember(
        self,
        content: str,
        category: str = MemoryCategory.LONG_TERM_FACT.value,
        source: str = "user",
        confidence: float = 1.0,
        sensitivity: str = "normal",
        expires_at: str = "",
        confirmed: bool = True,
    ) -> dict[str, Any]:
        txt = clean(content)
        if not Store.allowed(txt):
            raise MitraProblem("Sensitive content (passwords, tokens, API keys, long IDs) cannot be stored in memory.")
        if category not in {c.value for c in MemoryCategory}:
            category = MemoryCategory.LONG_TERM_FACT.value
        # Deduplicate near-identical records inside same category
        norm_new = words(txt)
        for existing in self.list_all(category=category):
            if words(existing["content"]) == norm_new:
                return self.update(
                    existing["id"],
                    content=txt,
                    confidence=max(existing["confidence"], confidence),
                    confirmed=confirmed or existing["confirmed"],
                )
        return self._insert_raw(
            content=txt,
            category=category,
            source=source,
            confidence=confidence,
            confirmed=confirmed,
            sensitivity=sensitivity,
            expires_at=expires_at,
        )

    def get(self, memory_id: int) -> dict[str, Any] | None:
        with self.store._lock:
            r = self.store._conn.execute(
                "SELECT id, content, category, source, confidence, sensitivity, expires_at, confirmed, embedding_model, created_at, updated_at "
                "FROM memories WHERE id=? LIMIT 1",
                (int(memory_id),),
            ).fetchone()
            return self._row_to_dict(r) if r else None

    @staticmethod
    def _row_to_dict(r: Any) -> dict[str, Any]:
        return {
            "id": r["id"],
            "content": r["content"],
            "category": r["category"],
            "source": r["source"],
            "confidence": round(float(r["confidence"]), 3),
            "sensitivity": r["sensitivity"],
            "expiresAt": r["expires_at"],
            "confirmed": r["confirmed"] == 1,
            "embeddingModel": r["embedding_model"],
            "createdAt": r["created_at"],
            "updatedAt": r["updated_at"],
        }

    def list_all(self, category: str | None = None, include_expired: bool = False) -> list[dict[str, Any]]:
        self.prune_expired() if not include_expired else None
        sql = (
            "SELECT id, content, category, source, confidence, sensitivity, expires_at, confirmed, embedding_model, created_at, updated_at "
            "FROM memories "
        )
        params: list[Any] = []
        if category:
            sql += "WHERE category=? "
            params.append(category)
        sql += "ORDER BY updated_at DESC, id DESC"
        with self.store._lock:
            rows = self.store._conn.execute(sql, params).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def update(
        self,
        memory_id: int,
        content: str | None = None,
        category: str | None = None,
        confidence: float | None = None,
        confirmed: bool | None = None,
    ) -> dict[str, Any]:
        cur = self.get(memory_id)
        if not cur:
            raise MitraProblem("Memory record not found.")
        new_content = clean(content) if content is not None else cur["content"]
        if not Store.allowed(new_content):
            raise MitraProblem("Updated memory contains blocked sensitive content.")
        new_cat = category if (category and category in {c.value for c in MemoryCategory}) else cur["category"]
        new_conf = float(confidence) if confidence is not None else float(cur["confidence"])
        new_confd = cur["confirmed"] if confirmed is None else bool(confirmed)
        now = _now_iso()
        vec, model_id = self._embed(new_content, is_query=False)
        with self.store._lock:
            self.store._conn.execute(
                "UPDATE memories SET content=?, category=?, confidence=?, confirmed=?, embedding_model=?, updated_at=? WHERE id=?",
                (new_content, new_cat, new_conf, 1 if new_confd else 0, model_id, now, int(memory_id)),
            )
            self.store._conn.execute(
                "INSERT OR REPLACE INTO memory_embeddings(memory_id, model_id, vector_json, updated_at) VALUES(?, ?, ?, ?)",
                (int(memory_id), model_id, json.dumps(vec), now),
            )
            self.store._conn.commit()
        return self.get(memory_id)  # type: ignore[return-value]

    def delete(self, memory_id: int) -> bool:
        with self.store._lock:
            self.store._conn.execute("DELETE FROM memory_embeddings WHERE memory_id=?", (int(memory_id),))
            cur = self.store._conn.execute("DELETE FROM memories WHERE id=?", (int(memory_id),))
            self.store._conn.commit()
            return cur.rowcount > 0

    def forget_matching(self, query: str) -> int:
        """Delete memories matching a user forget instruction (including derived embeddings)."""
        q_norm = words(query)
        if not q_norm:
            return 0
        hits = self.search(query, top_k=10, min_score=0.22)
        deleted = 0
        # Also remove exact keyword matches on preference topics like "language preference"
        q_tokens = {t for t in q_norm.split() if len(t) >= 3 and t not in ("the", "my", "about", "forget")}
        seen_ids: set[int] = set()
        for h in hits:
            if h["id"] not in seen_ids:
                self.delete(h["id"])
                seen_ids.add(h["id"])
                deleted += 1
        for rec in self.list_all():
            if rec["id"] in seen_ids:
                continue
            r_tokens = set(words(rec["content"]).split())
            if q_tokens and q_tokens.intersection(r_tokens) and ("language" in q_tokens and ("telugu" in r_tokens or "english" in r_tokens or "language" in r_tokens)):
                self.delete(rec["id"])
                seen_ids.add(rec["id"])
                deleted += 1
        return deleted

    def search(self, query: str, top_k: int = 6, category: str | None = None, min_score: float = 0.08) -> list[dict[str, Any]]:
        """Hybrid semantic cosine + keyword overlap ranking."""
        q = clean(query)
        if not q:
            return []
        self.prune_expired()
        q_vec, q_model = self._embed(q, is_query=True)
        q_tokens = set(words(q).split())

        sql = (
            "SELECT m.id, m.content, m.category, m.source, m.confidence, m.sensitivity, "
            "m.expires_at, m.confirmed, m.embedding_model, m.created_at, m.updated_at, "
            "e.model_id, e.vector_json "
            "FROM memories m LEFT JOIN memory_embeddings e ON m.id = e.memory_id "
        )
        params: list[Any] = []
        if category:
            sql += "WHERE m.category=? "
            params.append(category)
        with self.store._lock:
            rows = self.store._conn.execute(sql, params).fetchall()

        scored: list[tuple[float, dict[str, Any]]] = []
        for r in rows:
            rec = self._row_to_dict(r)
            vec_score = 0.0
            if r["vector_json"] and r["model_id"] == q_model:
                try:
                    vec = json.loads(r["vector_json"])
                    vec_score = max(0.0, _cosine(q_vec, vec))
                except Exception:
                    vec_score = 0.0
            r_tokens = set(words(rec["content"]).split())
            kw_score = (len(q_tokens.intersection(r_tokens)) / max(1, len(q_tokens))) if q_tokens else 0.0
            exact_bonus = 0.25 if words(q) in words(rec["content"]) else 0.0
            conf_boost = 0.1 * float(rec["confidence"]) + (0.08 if rec["confirmed"] else 0.0)
            score = 0.55 * vec_score + 0.35 * kw_score + exact_bonus + conf_boost
            if score >= min_score:
                rec["score"] = round(score, 4)
                scored.append((score, rec))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in scored[: max(1, top_k)]]

    def prune_expired(self) -> int:
        now = _now_iso()
        with self.store._lock:
            ids = [
                r["id"]
                for r in self.store._conn.execute(
                    "SELECT id FROM memories WHERE expires_at != '' AND expires_at <= ?", (now,)
                ).fetchall()
            ]
            for mid in ids:
                self.store._conn.execute("DELETE FROM memory_embeddings WHERE memory_id=?", (mid,))
                self.store._conn.execute("DELETE FROM memories WHERE id=?", (mid,))
            if ids:
                self.store._conn.commit()
            return len(ids)

    def reset(self, category: str | None = None) -> int:
        with self.store._lock:
            if category:
                ids = [r["id"] for r in self.store._conn.execute("SELECT id FROM memories WHERE category=?", (category,)).fetchall()]
                for mid in ids:
                    self.store._conn.execute("DELETE FROM memory_embeddings WHERE memory_id=?", (mid,))
                    self.store._conn.execute("DELETE FROM memories WHERE id=?", (mid,))
                self.store._conn.commit()
                return len(ids)
            cur = self.store._conn.execute("SELECT COUNT(*) AS c FROM memories").fetchone()
            count = int(cur["c"]) if cur else 0
            self.store._conn.execute("DELETE FROM memory_embeddings")
            self.store._conn.execute("DELETE FROM memories")
            self.store._conn.commit()
            return count

    def export(self) -> dict[str, Any]:
        return {
            "embeddingModel": self._embedding_model_id,
            "count": len(self.list_all()),
            "memories": [
                {**m, "content": redact_secrets(m["content"])}
                for m in self.list_all()
            ],
        }

    def status(self) -> dict[str, Any]:
        rows = self.list_all()
        by_cat: dict[str, int] = {}
        for m in rows:
            by_cat[m["category"]] = by_cat.get(m["category"], 0) + 1
        return {
            "embeddingModel": self._embedding_model_id,
            "e5Available": self._embedding_model_id == _E5_MODEL_ID,
            "total": len(rows),
            "byCategory": by_cat,
            "encryptionNote": "SQLite file is local unencrypted; secrets/API keys use Windows Credential Manager/DPAPI.",
        }
