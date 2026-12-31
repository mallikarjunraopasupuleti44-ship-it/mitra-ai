"""Local AI Model Manager for MITRA 7 (Ollama default, zero mandatory cloud APIs).

Manages:
- Curated Qwen3 profiles (qwen3:1.7b, qwen3:4b, qwen3:8b) + any locally installed Ollama tags.
- Hardware-aware model recommendations using ACTUAL available RAM (not only total installed RAM).
- Health checks, warm-up, explicit unload (keep_alive=0), and idle resource cleanup.
- Never downloads huge models silently and never falls back to cloud APIs on local failure.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from typing import Any

from .contracts import ModelProfile
from .ollama_client import OLLAMA_BASE, list_models
from .performance_manager import PerformanceManager

RECOMMENDED_PROFILES: list[ModelProfile] = [
    ModelProfile(
        tier="low",
        tag="qwen3:1.7b",
        min_avail_ram_gb=2.0,
        min_total_ram_gb=8.0,
        context_length=4096,
        approx_size_gb=1.4,
        description="Low-resource quantized model ideal for 8 GB laptops or background multitask loads.",
    ),
    ModelProfile(
        tier="balanced",
        tag="qwen3:4b",
        min_avail_ram_gb=4.0,
        min_total_ram_gb=16.0,
        context_length=8192,
        approx_size_gb=2.6,
        description="Balanced everyday reasoning, multilingual understanding, and structured planning.",
    ),
    ModelProfile(
        tier="advanced",
        tag="qwen3:8b",
        min_avail_ram_gb=7.5,
        min_total_ram_gb=24.0,
        context_length=16384,
        approx_size_gb=5.2,
        description="Higher-capacity reasoning model for 24–32 GB+ systems with headroom.",
    ),
]

VISION_CANDIDATES: list[ModelProfile] = [
    ModelProfile(
        tier="vision-lite",
        tag="moondream:latest",
        min_avail_ram_gb=2.2,
        min_total_ram_gb=8.0,
        context_length=2048,
        approx_size_gb=1.7,
        description="Lightweight local vision model for occasional screenshot explanations.",
        supports_vision=True,
    ),
    ModelProfile(
        tier="vision-balanced",
        tag="qwen2.5vl:3b",
        min_avail_ram_gb=4.5,
        min_total_ram_gb=16.0,
        context_length=4096,
        approx_size_gb=3.2,
        description="Higher-accuracy local vision-language model for UI/code screenshots.",
        supports_vision=True,
    ),
]


class ModelManager:
    def __init__(self, perf: PerformanceManager | None = None) -> None:
        self.perf = perf or PerformanceManager()
        self._lock = threading.RLock()
        self._status_cache: dict[str, Any] = {"available": False, "models": [], "checkedAt": 0.0}
        self.active_model: str = ""
        self.last_inference_ts: float = 0.0
        self.warmed_models: set[str] = set()

    def health_check(self, force: bool = False, timeout: float = 1.5) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            if not force and (now - self._status_cache["checkedAt"] < 15.0):
                return dict(self._status_cache)
        info = list_models(timeout=timeout)
        with self._lock:
            self._status_cache = {
                "available": bool(info.get("available")),
                "models": list(info.get("models") or []),
                "checkedAt": now,
            }
            return dict(self._status_cache)

    def detect_cached_manifests(self) -> list[str]:
        """Inspect ~/.ollama/models/manifests offline without starting the Ollama daemon."""
        from pathlib import Path

        root = Path.home() / ".ollama" / "models" / "manifests" / "registry.ollama.ai" / "library"
        if not root.exists():
            return []
        tags: list[str] = []
        try:
            for model_dir in sorted(root.iterdir()):
                if not model_dir.is_dir():
                    continue
                for tag_file in sorted(model_dir.iterdir()):
                    if tag_file.is_file():
                        tags.append(f"{model_dir.name}:{tag_file.name}")
        except OSError:
            return []
        return tags

    def recommend(self, hardware: dict[str, Any] | None = None) -> dict[str, Any]:
        hw = hardware or self.perf.detect_hardware()
        total = float(hw.get("totalRamGiB", 0))
        avail = float(hw.get("availableRamGiB", 0))
        installed = set(self.detect_cached_manifests()) | set(self.health_check().get("models") or [])

        # Pick largest profile that fits BOTH total and currently available RAM
        chosen = RECOMMENDED_PROFILES[0]
        for prof in RECOMMENDED_PROFILES:
            if total >= prof.min_total_ram_gb and avail >= prof.min_avail_ram_gb:
                chosen = prof

        # Prefer already-installed compatible model if recommended Qwen3 tag isn't pulled yet
        installed_best = None
        if chosen.tag in installed:
            installed_best = chosen.tag
        else:
            for pref in ("qwen3:4b", "qwen3:1.7b", "qwen3:8b", "llama3.2:latest", "qwen:latest"):
                if pref in installed:
                    installed_best = pref
                    break
            if not installed_best:
                non_vision = [m for m in sorted(installed) if not any(v in m.lower() for v in ("moondream", "llava", "vl"))]
                installed_best = non_vision[0] if non_vision else None

        vision_installed = [m for m in sorted(installed) if any(v in m.lower() for v in ("moondream", "llava", "qwen2.5vl", "vision"))]

        return {
            "recommendedTag": chosen.tag,
            "recommendedTier": chosen.tier,
            "reason": (
                f"Detected {total:.1f} GiB total RAM ({avail:.1f} GiB currently available). "
                f"{chosen.tag} fits current memory headroom cleanly."
            ),
            "installedReadyModel": installed_best,
            "installedManifests": sorted(installed),
            "installedVisionModels": vision_installed,
            "profiles": [
                {
                    "tier": p.tier,
                    "tag": p.tag,
                    "installed": p.tag in installed,
                    "approxSizeGiB": p.approx_size_gb,
                    "contextLength": p.context_length,
                    "minAvailRamGiB": p.min_avail_ram_gb,
                    "description": p.description,
                }
                for p in RECOMMENDED_PROFILES
            ],
            "visionProfiles": [
                {
                    "tier": p.tier,
                    "tag": p.tag,
                    "installed": p.tag in installed,
                    "approxSizeGiB": p.approx_size_gb,
                    "description": p.description,
                }
                for p in VISION_CANDIDATES
            ],
            "installCommand": f"ollama pull {chosen.tag}",
            "note": "Model recommendations are starting guidelines; actual speed depends on active apps and CPU/GPU load.",
        }

    def resolve_model(self, requested: str = "") -> str | None:
        info = self.health_check()
        models = info.get("models") or []
        if not info.get("available") or not models:
            return None
        if requested and requested in models:
            return requested
        for pref in ("qwen3:4b", "qwen3:1.7b", "qwen3:8b", "llama3.2:latest", "qwen:latest"):
            if pref in models:
                return pref
        non_vis = [m for m in models if not any(v in m.lower() for v in ("moondream", "llava", "vl"))]
        return non_vis[0] if non_vis else models[0]

    def warm_up(self, model: str, timeout: float = 30.0) -> bool:
        """Warm a local Ollama model with keep_alive without running expensive generation."""
        chosen = self.resolve_model(model)
        if not chosen:
            return False
        keep = self.perf.config().get("ollamaKeepAlive", "5m")
        payload = json.dumps({"model": chosen, "prompt": "", "keep_alive": keep}).encode("utf-8")
        try:
            req = urllib.request.Request(
                f"{OLLAMA_BASE}/api/generate",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout):
                pass
            with self._lock:
                self.active_model = chosen
                self.last_inference_ts = time.time()
                self.warmed_models.add(chosen)
            self.perf.mark_loaded("ollama:" + chosen)
            return True
        except Exception:
            return False

    def unload_model(self, model: str = "") -> bool:
        """Unload model from RAM/VRAM via keep_alive=0."""
        target = model or self.active_model
        if not target:
            return False
        payload = json.dumps({"model": target, "prompt": "", "keep_alive": 0}).encode("utf-8")
        try:
            req = urllib.request.Request(
                f"{OLLAMA_BASE}/api/generate",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10):
                pass
            with self._lock:
                self.warmed_models.discard(target)
                if self.active_model == target:
                    self.active_model = ""
            self.perf.mark_unloaded("ollama:" + target)
            return True
        except Exception:
            return False

    def snapshot(self) -> dict[str, Any]:
        health = self.health_check()
        rec = self.recommend()
        return {
            "provider": "ollama",
            "ollamaAvailable": health["available"],
            "runningModels": health["models"],
            "activeModel": self.active_model,
            "warmedModels": sorted(self.warmed_models),
            **rec,
        }
