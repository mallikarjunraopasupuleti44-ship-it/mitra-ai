"""Optional local Ollama client (OFF by default so MITRA Core remains deterministic)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

OLLAMA_BASE = "http://127.0.0.1:11434"


def list_models(timeout: float = 1.5) -> dict[str, Any]:
    try:
        req = urllib.request.Request(f"{OLLAMA_BASE}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            return {"available": True, "models": models}
    except Exception:
        return {"available": False, "models": []}


def chat(prompt: str, model: str, mode: str = "Automatic", language: str = "English", timeout: float = 45.0) -> str:
    lang_hint = (
        "Reply in friendly Telugu-English mix (Tenglish, Roman script)."
        if language == "Telugu + English"
        else ("Reply in Telugu script." if language == "Telugu" else "Reply clearly and concisely in English.")
    )
    system = (
        f"You are MITRA, a calm, sharp local Windows desktop assistant. Personality style: {mode}. "
        f"{lang_hint} Keep answers concise (under 6 short sentences unless explaining code). "
        "Do not claim you executed a desktop action."
    )
    payload = json.dumps(
        {
            "model": model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{OLLAMA_BASE}/api/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        msg = (data.get("message") or {}).get("content", "").strip()
        return msg or "Ollama returned an empty response."
