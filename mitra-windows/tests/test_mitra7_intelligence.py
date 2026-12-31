"""MITRA 7 Intelligence Core, Model Manager & Ollama streaming tests (offline mocked)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import ollama_client  # noqa: E402
from backend.contracts import CancellationToken, RoutingLevel  # noqa: E402
from backend.core import MitraProblem  # noqa: E402
from backend.intelligence_core import IntelligenceCore  # noqa: E402
from backend.intent_engine import parse_intents  # noqa: E402
from backend.model_manager import ModelManager  # noqa: E402
from backend.performance_manager import PerformanceManager  # noqa: E402
from backend.personality import PersonalityEngine  # noqa: E402
from backend.semantic_memory import SemanticMemory  # noqa: E402
from backend.store import Store  # noqa: E402


class IntelligenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name))
        self.perf = PerformanceManager("balanced")
        self.models = ModelManager(self.perf)
        self.memory = SemanticMemory(self.store)
        self.personality = PersonalityEngine()
        self.core = IntelligenceCore(self.models, self.memory, self.personality, self.perf)

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def test_four_level_routing(self) -> None:
        _, i1 = parse_intents("Open Chrome")
        self.assertEqual(self.core.classify_level(i1), RoutingLevel.INSTANT)

        _, i2 = parse_intents("What is on my screen?")
        self.assertEqual(self.core.classify_level(i2), RoutingLevel.CONTEXTUAL)

        _, i3 = parse_intents("Why does quantum tunneling happen in semiconductors?")
        self.assertEqual(self.core.classify_level(i3), RoutingLevel.LOCAL_AI)

        _, i4 = parse_intents("Research top 5 AI laptops under 1 lakh")
        self.assertEqual(self.core.classify_level(i4), RoutingLevel.AUTONOMOUS)

    def test_hardware_based_model_recommendation(self) -> None:
        with patch.object(self.models, "detect_cached_manifests", return_value=[]), patch.object(
            self.models, "health_check", return_value={"available": False, "models": [], "checkedAt": 1.0}
        ):
            rec_8 = self.models.recommend({"totalRamGiB": 8.0, "availableRamGiB": 2.5})
            self.assertEqual(rec_8["recommendedTag"], "qwen3:1.7b")
            rec_16 = self.models.recommend({"totalRamGiB": 16.0, "availableRamGiB": 6.0})
            self.assertEqual(rec_16["recommendedTag"], "qwen3:4b")
            rec_32 = self.models.recommend({"totalRamGiB": 32.0, "availableRamGiB": 18.0})
            self.assertEqual(rec_32["recommendedTag"], "qwen3:8b")

    def test_no_cloud_fallback_when_ollama_unavailable(self) -> None:
        with patch.object(self.models, "resolve_model", return_value=None):
            with self.assertRaises(MitraProblem) as ctx:
                self.core.answer_local("Explain recursion", "", "Automatic", "English")
            self.assertIn("will not send data to the cloud", ctx.exception.message)

    def test_answer_local_streaming_and_rag_memory(self) -> None:
        self.memory.remember("I prefer short Telugu explanations", category="preference", confirmed=True)
        tokens: list[str] = []

        def fake_chat(**kwargs):
            self.assertIn("short Telugu explanations", kwargs.get("memory_context", ""))
            cb = kwargs.get("on_token")
            if cb:
                cb("Hello ")
                cb("world!")
            return "Hello world!"

        with patch.object(self.models, "resolve_model", return_value="qwen3:4b"), patch.object(
            ollama_client, "chat", side_effect=fake_chat
        ):
            ans, chosen = self.core.answer_local("Explain Telugu preference", "qwen3:4b", "Automatic", "English", on_token=tokens.append)
        self.assertEqual(chosen, "qwen3:4b")
        self.assertEqual(ans, "Hello world!")
        self.assertEqual(tokens, ["Hello ", "world!"])

    def test_context_truncation_and_json_validation(self) -> None:
        msgs = [{"role": "system", "content": "SYS"}] + [
            {"role": "user", "content": "A" * 800} for _ in range(10)
        ]
        trunc = ollama_client.truncate_messages(msgs, max_chars=2200)
        self.assertEqual(trunc[0]["role"], "system")
        self.assertLessEqual(sum(len(m["content"]) for m in trunc), 2200)

        with patch.object(ollama_client, "chat_messages", return_value='{"action": "finish", "summary": "done"}'):
            parsed = ollama_client.chat_json([{"role": "user", "content": "done?"}], "qwen3:4b", required_keys=("action",))
            self.assertEqual(parsed["action"], "finish")
        with patch.object(ollama_client, "chat_messages", return_value="not json"):
            with self.assertRaises(MitraProblem):
                ollama_client.chat_json([{"role": "user", "content": "broken"}], "qwen3:4b", required_keys=("action",))

        tok = CancellationToken()
        tok.cancel("stop")
        with self.assertRaises(MitraProblem):
            ollama_client.chat("hello", "qwen3:4b", cancel_token=tok)

    def test_telugu_time_reply_and_profiles(self) -> None:
        en = self.core.quick_time_reply("English")
        te = self.core.quick_time_reply("Telugu")
        self.assertIn("It is ", en)
        self.assertIn("సమయం", te)
        cfg_eco = self.perf.set_profile("eco")
        self.assertEqual(cfg_eco["maxLoadedHeavyModels"], 1)


if __name__ == "__main__":
    unittest.main()
