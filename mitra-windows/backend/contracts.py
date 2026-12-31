"""MITRA 7 typed data contracts and lifecycle state machines."""
from __future__ import annotations

import enum
import time
import uuid
from dataclasses import dataclass, field
from typing import Any


class VoiceState(str, enum.Enum):
    IDLE = "IDLE"
    LISTENING_FOR_WAKE_WORD = "LISTENING_FOR_WAKE_WORD"
    LISTENING = "LISTENING"
    TRANSCRIBING = "TRANSCRIBING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"
    EXECUTING = "EXECUTING"
    PAUSED = "PAUSED"
    CANCELLED = "CANCELLED"
    ERROR = "ERROR"


class ControlMode(str, enum.Enum):
    ASSISTANT = "assistant"
    OPERATOR = "operator"
    AUTONOMOUS = "autonomous"


class TaskLifecycle(str, enum.Enum):
    PENDING = "PENDING"
    PLANNING = "PLANNING"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    RUNNING = "RUNNING"
    VERIFYING = "VERIFYING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class RoutingLevel(int, enum.Enum):
    INSTANT = 1
    CONTEXTUAL = 2
    LOCAL_AI = 3
    AUTONOMOUS = 4


class PermissionLevel(int, enum.Enum):
    READ_ONLY = 0
    LOW_RISK_REVERSIBLE = 1
    EXPLICIT_CONFIRMATION = 2
    BLOCKED = 3

    @property
    def label(self) -> str:
        return self.name.lower()


class MemoryCategory(str, enum.Enum):
    SHORT_TERM = "short_term"
    LONG_TERM_FACT = "long_term_fact"
    PREFERENCE = "preference"
    TASK_PROJECT = "task_project"
    PROCEDURAL = "procedural"
    ROUTINE = "routine"


class ResourceProfile(str, enum.Enum):
    ECO = "eco"
    BALANCED = "balanced"
    PERFORMANCE = "performance"


@dataclass(frozen=True)
class ModelProfile:
    tier: str
    tag: str
    min_avail_ram_gb: float
    min_total_ram_gb: float
    context_length: int
    approx_size_gb: float
    description: str
    supports_vision: bool = False


@dataclass
class EventEnvelope:
    topic: str
    payload: dict[str, Any]
    source: str = "core"
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.event_id,
            "topic": self.topic,
            "source": self.source,
            "timestamp": round(self.timestamp, 3),
            "payload": self.payload,
        }


@dataclass
class CancellationToken:
    """Thread-safe cooperative cancellation token."""

    _cancelled: bool = False
    reason: str = ""

    def cancel(self, reason: str = "Cancelled by user.") -> None:
        self._cancelled = True
        self.reason = reason

    def reset(self) -> None:
        self._cancelled = False
        self.reason = ""

    @property
    def cancelled(self) -> bool:
        return self._cancelled


@dataclass
class VerificationResult:
    ok: bool
    evidence: str
    rule: str = ""
    checked_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "evidence": self.evidence,
            "rule": self.rule,
            "checkedAt": round(self.checked_at, 3),
        }


@dataclass
class ApprovalBinding:
    """Action-bound, expiring, single-use approval token preventing replay or argument tampering."""

    approval_id: str
    task_id: str
    step_id: str
    action: str
    args_digest: str
    title: str
    detail: str
    created_at: float
    expires_at: float
    used: bool = False
    decision: bool | None = None
    edits: dict[str, Any] = field(default_factory=dict)

    @property
    def expired(self) -> bool:
        return time.time() > self.expires_at


@dataclass
class ScreenSnapshot:
    layer_used: str
    foreground_app: str
    window_title: str
    process_name: str = ""
    monitor_count: int = 1
    ui_elements: list[dict[str, str]] = field(default_factory=list)
    ocr_text: str = ""
    vision_summary: str = ""
    paused_reason: str = ""
    untrusted: bool = True
    captured_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "layerUsed": self.layer_used,
            "foregroundApp": self.foreground_app,
            "windowTitle": self.window_title,
            "processName": self.process_name,
            "monitorCount": self.monitor_count,
            "uiElements": self.ui_elements[:40],
            "ocrText": self.ocr_text[:2400],
            "visionSummary": self.vision_summary[:1600],
            "pausedReason": self.paused_reason,
            "untrusted": self.untrusted,
            "capturedAt": round(self.captured_at, 3),
        }


@dataclass
class ProactiveAlert:
    category: str
    title: str
    message: str
    priority: str = "normal"  # low | normal | high
    suggested_action: str = ""
    dedupe_key: str = ""
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "title": self.title,
            "message": self.message,
            "priority": self.priority,
            "suggestedAction": self.suggested_action,
            "dedupeKey": self.dedupe_key,
            "createdAt": round(self.created_at, 3),
        }


@dataclass
class MemoryRecord:
    id: int | None
    content: str
    category: str
    created_at: str
    updated_at: str
    source: str = "user"
    confidence: float = 1.0
    sensitivity: str = "normal"
    expires_at: str = ""
    confirmed: bool = True
    embedding_model: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "content": self.content,
            "category": self.category,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "source": self.source,
            "confidence": round(self.confidence, 3),
            "sensitivity": self.sensitivity,
            "expiresAt": self.expires_at,
            "confirmed": self.confirmed,
            "embeddingModel": self.embedding_model,
        }
