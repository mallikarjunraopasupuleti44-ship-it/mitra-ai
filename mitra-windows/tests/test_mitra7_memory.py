"""MITRA 7 Semantic Memory (6 categories), migration, deletion & feedback inference tests."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.contracts import MemoryCategory  # noqa: E402
from backend.core import MitraProblem  # noqa: E402
from backend.feedback_engine import FeedbackEngine  # noqa: E402
from backend.semantic_memory import SemanticMemory  # noqa: E402
from backend.store import Store  # noqa: E402


class MemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name))
        self.store.save_note("I prefer concise English replies")  # legacy MITRA 6 note
        self.mem = SemanticMemory(self.store)
        self.fb = FeedbackEngine(self.store, self.mem)

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def test_legacy_migration_and_six_categories(self) -> None:
        all_rows = self.mem.list_all()
        self.assertTrue(any("concise English replies" in r["content"] for r in all_rows))
        self.assertGreaterEqual(self.store.schema_version(), 2)

        for cat in MemoryCategory:
            self.mem.remember(f"Sample memory for {cat.value}", category=cat.value, confirmed=True)
        present = {r["category"] for r in self.mem.list_all()}
        for cat in MemoryCategory:
            self.assertIn(cat.value, present)

    def test_semantic_search_dedupe_update_and_delete_embedding(self) -> None:
        r1 = self.mem.remember("I prefer short Telugu explanations for Python", category="preference")
        r2 = self.mem.remember("I prefer short Telugu explanations for Python", category="preference")
        self.assertEqual(r1["id"], r2["id"])  # deduplicated

        hits = self.mem.search("Telugu explanations preference", top_k=3)
        self.assertTrue(any(h["id"] == r1["id"] for h in hits))

        # Telugu script retrieval works offline via multilingual char/word n-grams
        self.mem.remember("నాకు తెలుగు వివరణలు బాగా అర్థమవుతాయి", category="preference")
        te_hits = self.mem.search("తెలుగు వివరణలు", top_k=3)
        self.assertTrue(any("తెలుగు వివరణలు" in h["content"] for h in te_hits))

        # Update & delete removes derived vector entry too
        upd = self.mem.update(r1["id"], content="I prefer concise Telugu coding explanations")
        self.assertIn("concise Telugu", upd["content"])
        self.assertTrue(self.mem.delete(r1["id"]))
        with self.store._lock:
            emb = self.store._conn.execute(
                "SELECT * FROM memory_embeddings WHERE memory_id=?", (r1["id"],)
            ).fetchone()
        self.assertIsNone(emb)

    def test_forget_matching_expiration_and_secret_block(self) -> None:
        self.mem.remember("Language preference is Telugu", category="preference")
        removed = self.mem.forget_matching("language preference")
        self.assertEqual(removed, 1)

        with self.assertRaises(MitraProblem):
            self.mem.remember("my password is supersecret", category="long_term_fact")

        # Expired memory pruned cleanly
        self.mem.remember("Short-lived note", category="short_term", expires_at="2020-01-01T00:00:00Z")
        pruned = self.mem.prune_expired()
        self.assertGreaterEqual(pruned, 1)

    def test_feedback_inferences_stay_unconfirmed_until_approved(self) -> None:
        for _ in range(5):
            self.fb.record_usage("project_open", "MitraPortal")
        sugg = self.fb.suggested_preferences()
        self.assertEqual(len(sugg), 1)
        self.assertFalse(sugg[0]["confirmed"])
        mid = sugg[0]["id"]
        approved = self.fb.approve_inference(mid)
        self.assertTrue(approved["confirmed"])
        self.assertEqual(len(self.fb.suggested_preferences()), 0)

        # Correction saves cleanly
        corr = self.fb.record_correction("open mail", "open gmail in chrome")
        self.assertTrue(corr["ok"])


if __name__ == "__main__":
    unittest.main()
