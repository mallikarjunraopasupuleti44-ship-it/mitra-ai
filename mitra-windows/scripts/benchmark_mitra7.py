"""Real-world local latency & resource benchmark for MITRA 7 (Windows)."""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.intent_engine import parse_intents  # noqa: E402
from backend.model_manager import ModelManager  # noqa: E402
from backend.performance_manager import PerformanceManager  # noqa: E402
from backend.security_engine import validate_command, validate_external_url  # noqa: E402
from backend.semantic_memory import SemanticMemory  # noqa: E402
from backend.store import Store  # noqa: E402
from backend.task_planner import build_plan  # noqa: E402
from backend.context_engine import ContextEngine  # noqa: E402


def _stats(samples_ms: list[float]) -> dict[str, float]:
    vals = sorted(samples_ms)
    return {
        "samples": len(vals),
        "avgMs": round(sum(vals) / len(vals), 3),
        "p95Ms": round(vals[min(len(vals) - 1, int(len(vals) * 0.95))], 3),
        "maxMs": round(vals[-1], 3),
    }


def main() -> None:
    perf = PerformanceManager()
    t0 = time.perf_counter()
    hw = perf.detect_hardware(force=True, sync_wmi=True)
    hw_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    mm = ModelManager(perf)
    rec = mm.recommend(hw)

    # 1. Deterministic intent parsing + planning benchmark (English + Telugu/Tenglish)
    cmds = [
        "Open Chrome",
        "Mitra, Chrome open cheyyi",
        "open whatsapp web in chrome",
        "Volume penchu",
        "What time is it?",
        "Show desktop",
        "Research top 5 AI laptops under 1 lakh",
        "Explain Java loops in Telugu",
        "Remember that I prefer short Telugu explanations",
        "open chrome, set volume to 50, and open vscode",
    ]
    ctx = ContextEngine()
    intent_ms: list[float] = []
    plan_ms: list[float] = []
    for _ in range(20):
        for c in cmds:
            s = time.perf_counter()
            _, intents = parse_intents(c)
            intent_ms.append((time.perf_counter() - s) * 1000.0)
            s2 = time.perf_counter()
            build_plan(c, intents, ctx, None, None)
            plan_ms.append((time.perf_counter() - s2) * 1000.0)

    # 2. Security validation benchmark (offline, resolve_dns=False)
    from backend.core import MitraProblem

    sec_ms: list[float] = []
    for _ in range(50):
        s = time.perf_counter()
        validate_command("git status")
        validate_command("powershell -ExecutionPolicy Bypass -Command whoami")
        validate_external_url("https://example.com", resolve_dns=False)
        try:
            validate_external_url("http://127.0.0.1:8080/admin", resolve_dns=False)
        except MitraProblem:
            pass
        sec_ms.append((time.perf_counter() - s) * 1000.0)

    # 3. SQLite + Semantic Memory insert & search benchmark (temp DB)
    mem_ins_ms: list[float] = []
    mem_srch_ms: list[float] = []
    with tempfile.TemporaryDirectory() as td:
        store = Store(Path(td))
        mem = SemanticMemory(store)
        try:
            seed = [
                "I prefer short Telugu explanations for coding topics",
                "My favorite Python web framework is FastAPI",
                "Keep terminal output concise and structured",
                "My main project uses React and Vite",
                "Remind me to review Java loops on weekends",
                "Use VS Code for all Python debugging",
                "Prefer metric units and 24-hour clock format",
                "నాకు తెలుగు వివరణలు సులభంగా అర్థమవుతాయి",
            ]
            for i in range(40):
                txt = f"{seed[i % len(seed)]} (entry {i})"
                s = time.perf_counter()
                mem.remember(txt, category="preference" if i % 2 == 0 else "long_term_fact")
                mem_ins_ms.append((time.perf_counter() - s) * 1000.0)
            queries = ["Telugu explanation preference", "Python framework", "తెలుగు వివరణలు", "debugging editor"]
            for _ in range(15):
                for q in queries:
                    s = time.perf_counter()
                    mem.search(q, top_k=5)
                    mem_srch_ms.append((time.perf_counter() - s) * 1000.0)
            embed_model = mem.status()["embeddingModel"]
        finally:
            store.close()

    report = {
        "hardware": hw,
        "hardwareDetectMs": hw_ms,
        "modelRecommendation": {
            "recommendedTag": rec["recommendedTag"],
            "installedReadyModel": rec["installedReadyModel"],
            "installedManifests": rec["installedManifests"],
            "ollamaDaemonRunning": mm.health_check()["available"],
        },
        "benchmarks": {
            "intentParse": _stats(intent_ms),
            "taskPlan": _stats(plan_ms),
            "securityValidate4Calls": _stats(sec_ms),
            "semanticMemoryInsert": _stats(mem_ins_ms),
            "semanticMemorySearch40Rows": _stats(mem_srch_ms),
            "embeddingBackend": embed_model,
        },
        "notes": [
            "Ollama daemon TTFT benchmark skipped if Ollama is not running locally.",
            "Whisper STT real-time factor requires live audio file/mic run and varies by model size.",
        ],
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
