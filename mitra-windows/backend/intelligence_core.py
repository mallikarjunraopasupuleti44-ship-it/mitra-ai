"""MITRA 7 4-Level Intelligence Router & Reasoning Core.

Routes requests cheaply and safely without calling an LLM for simple actions:
  LEVEL 1 — INSTANT: deterministic apps, folders, volume, media, time, greetings
  LEVEL 2 — CONTEXTUAL: follow-ups ("open that again", "close previous app", "what is on my screen?")
  LEVEL 3 — LOCAL_AI: local Ollama reasoning/summarization/code chat with RAG memory context
  LEVEL 4 — AUTONOMOUS: bounded multi-step goal orchestration with verified tools

Never falls back silently to cloud APIs when local inference fails.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from . import ollama_client
from .contracts import CancellationToken, RoutingLevel
from .core import MitraProblem
from .intent_engine import Intent
from .model_manager import ModelManager
from .performance_manager import PerformanceManager
from .personality import PersonalityEngine
from .semantic_memory import SemanticMemory


class IntelligenceCore:
    def __init__(
        self,
        model_manager: ModelManager,
        memory: SemanticMemory,
        personality: PersonalityEngine,
        perf: PerformanceManager,
    ) -> None:
        self.models = model_manager
        self.memory = memory
        self.personality = personality
        self.perf = perf

    def classify_level(self, intents: list[Intent]) -> RoutingLevel:
        if not intents:
            return RoutingLevel.LOCAL_AI
        kinds = {i.kind for i in intents}
        if "assignTask" in kinds:
            return RoutingLevel.AUTONOMOUS
        if kinds.intersection({"readScreen", "explainScreen", "openPrevious", "closeApp", "switchWindow"}) and any(
            not i.data.get("name") for i in intents if i.kind in ("closeApp", "switchWindow")
        ):
            return RoutingLevel.CONTEXTUAL
        if kinds.intersection({"readScreen", "explainScreen", "openPrevious"}):
            return RoutingLevel.CONTEXTUAL
        if kinds == {"unsupported"}:
            return RoutingLevel.LOCAL_AI
        return RoutingLevel.INSTANT

    def quick_time_reply(self, language: str) -> str:
        now = datetime.now()
        t = now.strftime("%I:%M %p").lstrip("0")
        d = now.strftime("%A, %B %d, %Y")
        if language in ("Telugu", "Telugu + English"):
            return f"ప్రస్తుతం సమయం {t} ({d})." if language == "Telugu" else f"Ippudu time {t} ({d})."
        return f"It is {t} on {d}."

    def answer_local(
        self,
        query: str,
        model_pref: str,
        mode: str,
        language: str,
        user_name: str = "",
        history: list[dict[str, str]] | None = None,
        screen_context: str = "",
        cancel_token: CancellationToken | None = None,
        on_token: Callable[[str], None] | None = None,
    ) -> tuple[str, str]:
        """Run local Ollama reasoning with RAG semantic memory context. Never uses cloud fallback."""
        chosen = self.models.resolve_model(model_pref)
        if not chosen:
            raise MitraProblem(
                "Local Ollama is not running or has no loaded model. Start Ollama locally (e.g., `ollama serve` and `ollama pull qwen3:4b`) — MITRA will not send data to the cloud."
            )

        # Pull concise relevant semantic memories (never include unconfirmed guesses as hard facts)
        mem_hits = self.memory.search(query, top_k=4, min_score=0.14)
        mem_lines = []
        for m in mem_hits:
            tag = "confirmed" if m.get("confirmed") else "inferred (unconfirmed)"
            mem_lines.append(f"- [{m['category']} · {tag}] {m['content']}")
        mem_ctx = "\n".join(mem_lines)
        if screen_context:
            mem_ctx = (mem_ctx + "\n\n" if mem_ctx else "") + screen_context

        keep_alive = self.perf.config().get("ollamaKeepAlive", "5m")
        ans = ollama_client.chat(
            prompt=query,
            model=chosen,
            mode=mode,
            language=language,
            user_name=user_name,
            memory_context=mem_ctx,
            history=history,
            cancel_token=cancel_token,
            on_token=on_token,
            keep_alive=keep_alive,
        )
        self.models.active_model = chosen
        self.perf.mark_loaded("ollama:" + chosen)
        return ans, chosen
