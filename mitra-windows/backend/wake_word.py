"""Local Wake-Word Detection for MITRA 7 ('Hey Mitra' / 'Mitra').

Honesty guarantee:
- Supports OpenWakeWord (`openwakeword`) when installed AND a genuine custom MITRA ONNX/TFLite
  model file is provided by the user.
- When no custom MITRA OpenWakeWord model is available, cleanly uses the improved local
  transcript-based wake-word detector with sensitivity, debounce, and false-trigger reduction.
- Never pretends a custom MITRA neural wake model is installed when it is not.
- Never persists continuous microphone audio to disk.
"""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path
from typing import Any

WAKE_PATTERNS = [
    re.compile(r"(?:^|[\s,.!?])(?:(?:hey|hi|ok|okay)\s+)(?:mith?raa?|meethra|mytra|మిత్రా?)(?:[\s,.!?]+|$)", re.IGNORECASE),
    re.compile(r"^\s*(?:mith?raa?|meethra|mytra|మిత్రా?)(?:[\s,.!?]+|$)", re.IGNORECASE),
]

_FALSE_TRIGGER_WORDS = {"mitochondria", "metropolitan", "metric", "matrix", "metro"}


class WakeWordDetector:
    def __init__(
        self,
        custom_model_path: str = "",
        threshold: float = 0.55,
        sensitivity: float = 0.65,
        debounce_seconds: float = 1.8,
        activation_timeout_seconds: float = 12.0,
        conversation_timeout_seconds: float = 15.0,
    ) -> None:
        self.custom_model_path = custom_model_path
        self.threshold = max(0.1, min(0.95, float(threshold)))
        self.sensitivity = max(0.1, min(1.0, float(sensitivity)))
        self.debounce_seconds = max(0.5, float(debounce_seconds))
        self.activation_timeout_seconds = max(4.0, float(activation_timeout_seconds))
        self.conversation_timeout_seconds = max(5.0, float(conversation_timeout_seconds))

        self._lock = threading.RLock()
        self._last_trigger_ts = 0.0
        self._oww_model: Any = None
        self._backend = "transcript"
        self._custom_model_ready = False
        self._init_optional_openwakeword()

    def _init_optional_openwakeword(self) -> None:
        """Load OpenWakeWord strictly if both the package AND a genuine custom MITRA model file exist."""
        path = Path(self.custom_model_path) if self.custom_model_path else None
        if not path or not path.is_file():
            self._backend = "transcript"
            self._custom_model_ready = False
            return
        try:
            from openwakeword.model import Model  # type: ignore[import-not-found]

            self._oww_model = Model(wakeword_models=[str(path)])
            self._backend = "openwakeword"
            self._custom_model_ready = True
        except Exception:
            self._oww_model = None
            self._backend = "transcript"
            self._custom_model_ready = False

    def status(self) -> dict[str, Any]:
        oww_pkg = False
        try:
            import openwakeword  # noqa: F401

            oww_pkg = True
        except Exception:
            pass
        return {
            "backend": self._backend,
            "openWakeWordInstalled": oww_pkg,
            "customModelLoaded": self._custom_model_ready,
            "customModelPath": self.custom_model_path if self._custom_model_ready else "",
            "note": (
                "Using custom MITRA OpenWakeWord model."
                if self._custom_model_ready
                else "No custom MITRA OpenWakeWord model installed; using local transcript-based wake detection ('Hey Mitra' / 'Mitra')."
            ),
            "threshold": round(self.threshold, 2),
            "sensitivity": round(self.sensitivity, 2),
            "debounceSeconds": self.debounce_seconds,
            "activationTimeoutSeconds": self.activation_timeout_seconds,
            "conversationTimeoutSeconds": self.conversation_timeout_seconds,
        }

    def check_audio_chunk(self, pcm_16k_float32: Any) -> bool:
        """Check raw 16kHz audio frame when a genuine OpenWakeWord model is loaded."""
        if not self._custom_model_ready or self._oww_model is None:
            return False
        try:
            import numpy as np

            pcm16 = (np.clip(pcm_16k_float32, -1.0, 1.0) * 32767.0).astype(np.int16)
            preds = self._oww_model.predict(pcm16)
            eff_thresh = max(0.15, self.threshold - (self.sensitivity - 0.5) * 0.25)
            score = max((float(v) for v in preds.values()), default=0.0)
            if score >= eff_thresh:
                return self._allow_trigger()
        except Exception:
            return False
        return False

    def check_transcript(self, transcript: str) -> tuple[bool, str]:
        """Return (triggered, remaining_command_after_wake) with false-trigger and debounce guards."""
        text = (transcript or "").strip()
        if not text:
            return False, ""
        low = text.lower()
        if any(fp in low for fp in _FALSE_TRIGGER_WORDS) and "hey mitra" not in low:
            return False, ""
        for pat in WAKE_PATTERNS:
            m = pat.search(text)
            if m:
                if not self._allow_trigger():
                    return False, ""
                after = (text[: m.start()] + " " + text[m.end() :]).strip(" ,.!?")
                return True, after
        # Sensitivity boost: allow soft single-word "mitra ..." when sensitivity is high
        if self.sensitivity >= 0.65 and re.search(r"\bmitr[ao]a?\b", low):
            if not self._allow_trigger():
                return False, ""
            after = re.sub(r"\bmitr[ao]a?\b", "", text, count=1, flags=re.IGNORECASE).strip(" ,.!?")
            return True, after
        return False, ""

    def _allow_trigger(self) -> bool:
        now = time.monotonic()
        with self._lock:
            if now - self._last_trigger_ts < self.debounce_seconds:
                return False
            self._last_trigger_ts = now
            return True

    def reset_debounce(self) -> None:
        with self._lock:
            self._last_trigger_ts = 0.0
