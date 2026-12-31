"""MITRA 7 API-First Background Execution Router.

Selects execution strategy in strict priority order:
  1. OFFICIAL_API             — Official app APIs / SDKs (WhatsApp Business, Gmail, Graph, GitHub)
  2. DIRECT_OS_API            — Direct Windows OS APIs (Win32, ctypes, pycaw, CoreAudio, filesystem)
  3. NATIVE_PYTHON_SUBPROCESS — Hidden Python / subprocess execution (CREATE_NO_WINDOW)
  4. HEADLESS_BROWSER         — Isolated MITRA-managed Playwright headless browser
  5. BACKGROUND_UIA           — Background semantic UI Automation where genuinely supported
  6. VISIBLE_AUTOMATION       — Last resort; requires EXPLICIT user permission (never silent!)

Execution modes:
  - BACKGROUND_FIRST (default): prefers 1..5; if only 6 exists, asks consent first.
  - BACKGROUND_ONLY           : strictly refuses 6 and reports the limitation honestly.
  - INTERACTIVE               : allows 6 when authorized by the user / permission engine.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Sequence


class ExecutionMode(str, enum.Enum):
    BACKGROUND_FIRST = "background_first"
    BACKGROUND_ONLY = "background_only"
    INTERACTIVE = "interactive"


class ExecutionStrategy(int, enum.Enum):
    OFFICIAL_API = 1
    DIRECT_OS_API = 2
    NATIVE_PYTHON_SUBPROCESS = 3
    HEADLESS_BROWSER = 4
    BACKGROUND_UIA = 5
    VISIBLE_AUTOMATION = 6

    @property
    def is_background(self) -> bool:
        return self != ExecutionStrategy.VISIBLE_AUTOMATION

    @property
    def label(self) -> str:
        return self.name.lower()


@dataclass(frozen=True)
class RouteDecision:
    allowed: bool
    strategy: ExecutionStrategy | None
    needs_visible_consent: bool
    reason: str
    mode: ExecutionMode

    def to_dict(self) -> dict[str, object]:
        return {
            "allowed": self.allowed,
            "strategy": self.strategy.label if self.strategy else None,
            "priority": int(self.strategy) if self.strategy else None,
            "isBackground": self.strategy.is_background if self.strategy else False,
            "needsVisibleConsent": self.needs_visible_consent,
            "reason": self.reason,
            "mode": self.mode.value,
        }


def parse_execution_mode(raw: str | None) -> ExecutionMode:
    val = (raw or "background_first").strip().lower()
    for m in ExecutionMode:
        if m.value == val:
            return m
    return ExecutionMode.BACKGROUND_FIRST


class ExecutionRouter:
    """Stateless priority-ordered execution strategy selector."""

    @staticmethod
    def select(
        available_strategies: Sequence[ExecutionStrategy],
        mode: ExecutionMode | str = ExecutionMode.BACKGROUND_FIRST,
        visible_approved: bool = False,
        operation_label: str = "this operation",
    ) -> RouteDecision:
        exec_mode = mode if isinstance(mode, ExecutionMode) else parse_execution_mode(mode)
        ordered = sorted(set(available_strategies), key=lambda s: int(s))

        if not ordered:
            return RouteDecision(
                allowed=False,
                strategy=None,
                needs_visible_consent=False,
                reason=f"No execution method is currently available for {operation_label}.",
                mode=exec_mode,
            )

        bg_choices = [s for s in ordered if s.is_background]
        if bg_choices:
            chosen = bg_choices[0]
            return RouteDecision(
                allowed=True,
                strategy=chosen,
                needs_visible_consent=False,
                reason=f"Selected Priority {int(chosen)} ({chosen.label}) to run without interrupting your work.",
                mode=exec_mode,
            )

        # Only VISIBLE_AUTOMATION is available — NEVER silently switch!
        if exec_mode == ExecutionMode.BACKGROUND_ONLY:
            return RouteDecision(
                allowed=False,
                strategy=None,
                needs_visible_consent=False,
                reason=(
                    f"{operation_label} cannot run in the background with currently connected accounts/tools, "
                    "and Execution Mode is set to BACKGROUND ONLY."
                ),
                mode=exec_mode,
            )

        if exec_mode == ExecutionMode.INTERACTIVE or visible_approved:
            return RouteDecision(
                allowed=True,
                strategy=ExecutionStrategy.VISIBLE_AUTOMATION,
                needs_visible_consent=False,
                reason=f"Visible automation authorized for {operation_label}.",
                mode=exec_mode,
            )

        return RouteDecision(
            allowed=False,
            strategy=ExecutionStrategy.VISIBLE_AUTOMATION,
            needs_visible_consent=True,
            reason=(
                f"{operation_label} has no permitted background integration connected. "
                "Would you like me to use visible automation instead?"
            ),
            mode=exec_mode,
        )
