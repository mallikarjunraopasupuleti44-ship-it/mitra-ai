"""Core types, string normalization helpers, and pipeline enums for MITRA 6 (Windows)."""
from __future__ import annotations

import enum
import re
from pathlib import Path


class MitraProblem(Exception):
    """User-facing error raised by MITRA subsystems."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


_PUNCT_AND_SPACE = re.compile(r"[\s\W_]+", re.UNICODE)


def clean(text: str) -> str:
    return (text or "").strip()


def words(text: str) -> str:
    """Lowercase text with punctuation/whitespace collapsed to single spaces (mirrors Swift String.words).

    Preserves Telugu Unicode marks (U+0C00..U+0C7F) so Telugu word matching works accurately.
    """
    if not text:
        return ""
    out: list[str] = []
    cur: list[str] = []
    for ch in text.lower():
        cp = ord(ch)
        is_telugu = 0x0C00 <= cp <= 0x0C7F
        if ch.isalnum() or is_telugu:
            cur.append(ch)
        else:
            if cur:
                out.append("".join(cur))
                cur = []
    if cur:
        out.append("".join(cur))
    return " ".join(out)


def matches(text: str, pattern: str) -> bool:
    return re.search(pattern, text or "") is not None


class RiskLevel(enum.IntEnum):
    LOW = 0
    MEDIUM = 1
    HIGH = 2
    BLOCKED = 3

    @property
    def label(self) -> str:
        return self.name.lower()


class PipelineStage(str, enum.Enum):
    VOICE_INPUT = "Voice Input"
    WAKE_DETECTION = "Wake Detection"
    SPEECH_RECOGNITION = "Speech Recognition"
    TEXT_NORMALIZATION = "Text Normalization"
    INTENT_CLASSIFICATION = "Intent Classification"
    CONTEXT_RESOLUTION = "Context Resolution"
    TASK_PLANNING = "Task Planning"
    SECURITY_VERIFICATION = "Security Verification"
    NATIVE_EXECUTION = "Native Execution"
    RESULT_VERIFICATION = "Result Verification"
    VOICE_RESPONSE = "Voice Response"


ALL_PIPELINE_STAGES = [s.value for s in PipelineStage]


def app_data_dir() -> Path:
    import os

    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / "Mitra"
