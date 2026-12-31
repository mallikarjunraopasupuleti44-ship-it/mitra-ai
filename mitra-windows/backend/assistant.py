"""MITRA 6 Assistant orchestrator & state machine for Windows."""
from __future__ import annotations

import os
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from . import automation, computer_controller, ollama_client, secrets_store
from .agent_engine import AgentEngine
from .background_executor import BackgroundExecutor
from .connection_manager import ConnectionManager
from .connectors import CalendarConnector, GitHubConnector, GmailConnector, OutlookConnector, WhatsAppConnector
from .context_engine import ContextEngine
from .contracts import CancellationToken, MemoryCategory, ProactiveAlert
from .core import ALL_PIPELINE_STAGES, MitraProblem, PipelineStage, RiskLevel, clean
from .event_bus import EventBus
from .execution_router import ExecutionRouter, ExecutionStrategy, parse_execution_mode
from .feedback_engine import FeedbackEngine
from .headless_browser import HeadlessBrowserEngine
from .intelligence_core import IntelligenceCore
from .intent_engine import parse_intents
from .model_manager import ModelManager
from .performance_manager import PerformanceManager
from .personality import PersonalityEngine
from .proactive_engine import ProactiveEngine
from .screen_awareness import ScreenAwarenessEngine
from .security_engine import ApprovalManager, redact_secrets
from .semantic_memory import SemanticMemory
from .store import Store
from .task_planner import PlannedStep, TaskPlan, build_plan, needs_user_approval
from .task_runner import TaskRunner
from .tools import system_tools, uia_tools
from .tutor import Tutor
from .voice_engine import NativeVoiceEngine


class Assistant:
    def __init__(self, store: Store | None = None, launcher_bat: Path | None = None):
        self.store = store or Store()
        self.launcher_bat = launcher_bat
        self.personality = PersonalityEngine()
        self.context = ContextEngine()
        self.context.load(self.store)

        self._lock = threading.RLock()
        self._listeners: list[Callable[[dict[str, Any]], None]] = []
        self.events = EventBus()

        # MITRA 7 subsystems (local-first, zero mandatory cloud APIs)
        self.perf = PerformanceManager(profile=self.store.preference("resource_profile") or "balanced")
        self.models = ModelManager(self.perf)
        self.memory = SemanticMemory(self.store)
        self.feedback = FeedbackEngine(self.store, self.memory)
        self.approvals = ApprovalManager(default_ttl_seconds=180.0)
        self.execution_mode: str = parse_execution_mode(self.store.preference("execution_mode")).value
        self.bg_executor = BackgroundExecutor(max_workers=4, on_update=lambda _j: self._emit_fast("bg_job", {"job": _j}))
        self.connections = ConnectionManager(self.store)
        self.headless_browser = HeadlessBrowserEngine()
        self.whatsapp = WhatsAppConnector(self.connections)
        self.gmail = GmailConnector(self.connections)
        self.outlook = OutlookConnector(self.connections)
        self.calendar = CalendarConnector(self.connections)
        self.github = GitHubConnector(self.connections)
        self.screen = ScreenAwarenessEngine(enabled=(self.store.preference("screen_awareness") or "0") == "1")
        self.intelligence = IntelligenceCore(self.models, self.memory, self.personality, self.perf)
        self.personality.configure(
            user_name=self.store.preference("user_name") or "",
            tone=self.store.preference("personality_tone") or "Balanced",
            response_length=self.store.preference("response_length") or "Concise",
            greeting_enabled=(self.store.preference("greeting_enabled") or "1") == "1",
        )
        self._active_cancel = CancellationToken()
        self.proactive = ProactiveEngine(
            store=self.store,
            on_alert=self._handle_proactive_alert,
            enabled=(self.store.preference("proactive_enabled") or "1") == "1",
        )
        self.proactive.focus_mode = (self.store.preference("focus_mode") or "0") == "1"

        # Core state
        self.turns: list[dict[str, Any]] = []
        self.running = False
        self.cancelled = False
        self.current_stage: str | None = None
        self.active_plan: TaskPlan | None = None
        self.active_step_index = 0
        self.active_mission_query = ""
        self.progress_fraction = 0.0
        self.outcome_time: float | None = None
        self.last_run_failed = False
        self.last_verified_event = ""
        self.last_error = ""
        self.timeline: list[str] = []
        self.warning: str | None = None

        # Pending confirmation dialog state (backed by task-bound expiring ApprovalManager)
        self._review: dict[str, Any] | None = None
        self._active_approval_id: str | None = None

        # Workspace undo stacks
        self.project: str = self.store.preference("active_project") or ""
        self.selected_file: str | None = None
        self.undo_moves_stack: list[list[dict[str, str]]] = []
        self.code_restore: dict[str, str] | None = None  # {"path": ..., "content": ...}

        # Preferences
        self.language: str = self.store.preference("preferred_language") or "Match me"
        self.mode: str = self.store.preference("personality_mode") or "Automatic"
        saved_cm = (self.store.preference("control_mode") or "operator").lower()
        self.control_mode: str = saved_cm if saved_cm in ("assistant", "operator", "autonomous") else "operator"
        self.direct_apps: bool = (self.store.preference("direct_apps") or "1") == "1"
        self.auto_open: bool = (self.store.preference("auto_open") or "1") == "1"
        self.use_notes: bool = (self.store.preference("use_notes") or "1") == "1"
        self.use_ollama: bool = (self.store.preference("use_ollama") or "0") == "1"
        self.ollama_model: str = self.store.preference("ollama_model") or ""
        self.llm_provider: str = self.store.preference("llm_provider") or "ollama"
        self.cloud_model: str = self.store.preference("cloud_model") or ""
        self._ollama_info: dict[str, Any] = {"available": False, "models": []}
        self._refresh_ollama_async()

        # Autonomous Agent Engine & Persistent Background Task Runner
        self.agent = AgentEngine()
        self.task_runner = TaskRunner(
            store=self.store,
            agent=self.agent,
            context_factory=lambda: {
                "store": self.store,
                "project": self.project,
                "llm_provider": self.llm_provider,
                "llm_model": self.cloud_model if self.llm_provider != "ollama" else self.ollama_model,
                "on_undo_moves": lambda undo: self.undo_moves_stack.append(undo),
                "connections": self.connections,
                "headless_browser": self.headless_browser,
                "whatsapp": self.whatsapp,
                "gmail": self.gmail,
                "outlook": self.outlook,
                "calendar": self.calendar,
                "github": self.github,
            },
            on_update=lambda: self._emit("state"),
            request_approval=lambda title, detail, tool_name, args: self._request_approval(
                title=title,
                detail=detail,
                approve_label="Approve Action",
                whatsapp_recipient=args.get("contact") if tool_name == "whatsapp_draft" else None,
                whatsapp_message=args.get("message") if tool_name == "whatsapp_draft" else None,
            )[0],
            get_llm_config=lambda: (
                self.llm_provider,
                self.cloud_model if self.llm_provider != "ollama" else self.ollama_model,
                self.language,
            ),
        )

        # Native offline voice engine (works in native desktop window and minimized to tray)
        self.voice_engine = NativeVoiceEngine(
            on_command=lambda txt: self.submit_command(txt, source="voice"),
            on_wake=lambda: self._emit_fast("wake"),
            on_stop=lambda: self.stop(),
            on_state=lambda vs: self._emit_fast("voice_state", {"voice": vs}),
            on_level=lambda lvl, levels=None, raw_rms=0.0, peak=0.0: self._emit_fast(
                "voice_level", {"level": lvl, "levels": levels or [], "rawRms": raw_rms, "peak": peak}
            ),
        )
        saved_mic = self.store.preference("mic_device")
        if saved_mic:
            self.voice_engine.preferred_device = saved_mic

        self.proactive.start()

        # Start local reminder scheduler
        self._stop_bg = False
        self._shutting_down = False
        self._reminder_thread = threading.Thread(target=self._reminder_loop, daemon=True)
        self._reminder_thread.start()

    def _handle_proactive_alert(self, alert: ProactiveAlert) -> None:
        if getattr(self, "_shutting_down", False):
            return
        self.events.publish("proactive_alert", alert.to_dict(), source="proactive")
        automation.notify_windows(f"MITRA 7 · {alert.title}", alert.message)
        self._add_turn("Mitra", f"[{alert.title}] {alert.message}", badge="PROACTIVE")
        self._emit_fast("proactive_alert", {"alert": alert.to_dict()})

    def shutdown(self) -> None:
        self._shutting_down = True
        self._stop_bg = True
        self.cancelled = True
        self._active_cancel.cancel("Shutdown")
        self.proactive.stop()
        self.voice_engine.stop()
        self.bg_executor.shutdown()
        self.task_runner.shutdown()
        self.approvals.cancel_all()
        time.sleep(0.05)
        self.store.close()

    def subscribe(self, fn: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            self._listeners.append(fn)

    def unsubscribe(self, fn: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            if fn in self._listeners:
                self._listeners.remove(fn)

    def _emit_fast(self, event_type: str, extra: dict[str, Any] | None = None) -> None:
        """Emit high-frequency telemetry/voice events without running a full workspace snapshot."""
        if getattr(self, "_shutting_down", False):
            return
        payload: dict[str, Any] = {"type": event_type}
        if extra:
            payload.update(extra)
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(payload)
            except Exception:
                pass

    def _emit(self, event_type: str = "state", extra: dict[str, Any] | None = None) -> None:
        if getattr(self, "_shutting_down", False):
            return
        try:
            snap = self.snapshot()
        except Exception:
            return
        payload = {"type": event_type, "state": snap}
        if extra:
            payload.update(extra)
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(payload)
            except Exception:
                pass

    def _refresh_ollama_async(self) -> None:
        def worker() -> None:
            info = ollama_client.list_models()
            if getattr(self, "_shutting_down", False):
                return
            with self._lock:
                self._ollama_info = info
                if not self.ollama_model and info["models"]:
                    # Prefer llama3.2 or qwen over vision-only moondream
                    preferred = next(
                        (m for m in info["models"] if "llama" in m or "qwen" in m),
                        info["models"][0],
                    )
                    self.ollama_model = preferred
            self._emit("state")

        threading.Thread(target=worker, daemon=True).start()

    def _reminder_loop(self) -> None:
        while not self._stop_bg:
            try:
                now = datetime.now()
                for rem in self.store.reminders(include_delivered=False):
                    try:
                        due = datetime.fromisoformat(rem["dueIso"])
                    except ValueError:
                        continue
                    if due <= now:
                        self.store.mark_reminder_delivered(rem["id"])
                        msg = f"Reminder: {rem['title']}"
                        self.store.audit(msg)
                        automation.notify_windows("MITRA Reminder", rem["title"])
                        self._add_turn("Mitra", msg, badge="REMINDER")
                        self._emit("speak", {"text": msg})
            except Exception:
                pass
            time.sleep(2.0)

    def _add_turn(self, author: str, text: str, badge: str | None = None) -> dict[str, Any]:
        turn = {
            "id": str(uuid.uuid4()),
            "author": author,
            "text": text,
            "badge": badge,
            "timestamp": datetime.now().strftime("%H:%M"),
        }
        with self._lock:
            self.turns.append(turn)
            if len(self.turns) > 120:
                self.turns = self.turns[-120:]
        return turn

    def _set_stage(self, stage: PipelineStage) -> None:
        self.current_stage = stage.value
        self._emit("state")

    def _request_approval(
        self,
        title: str,
        detail: str,
        approve_label: str = "Approve",
        whatsapp_recipient: str | None = None,
        whatsapp_message: str | None = None,
        reminder: bool = False,
        reminder_title: str = "",
        reminder_due: str = "",
        task_id: str = "interactive",
        step_id: str = "",
        action: str = "confirm",
        args: dict[str, Any] | None = None,
    ) -> tuple[bool, dict[str, Any]]:
        binding = self.approvals.create(
            task_id=task_id,
            step_id=step_id or str(uuid.uuid4()),
            action=action,
            args=args or {},
            title=title,
            detail=detail,
            ttl_seconds=180.0,
        )
        with self._lock:
            self._active_approval_id = binding.approval_id
            self._review = {
                "id": binding.approval_id,
                "taskId": binding.task_id,
                "stepId": binding.step_id,
                "action": binding.action,
                "expiresAt": round(binding.expires_at, 3),
                "title": binding.title,
                "detail": binding.detail,
                "approveLabel": approve_label,
                "whatsAppRecipient": whatsapp_recipient,
                "whatsAppMessage": whatsapp_message,
                "reminder": reminder,
                "reminderTitle": reminder_title,
                "reminderDue": reminder_due,
            }
        self._emit("state")
        approved, edits = self.approvals.wait(binding.approval_id, timeout=180.0)
        with self._lock:
            if self._active_approval_id == binding.approval_id:
                self._active_approval_id = None
                self._review = None
        self._emit("state")
        return approved and not self.cancelled, edits

    def respond_approval(self, approved: bool, edits: dict[str, Any] | None = None, approval_id: str | None = None) -> bool:
        target_id = approval_id or self._active_approval_id
        if not target_id:
            return False
        return self.approvals.respond(target_id, bool(approved), edits=edits or {})

    def stop(self) -> None:
        self.cancelled = True
        self._active_cancel.cancel("Emergency stop.")
        self.approvals.cancel_all()
        self.voice_engine.emergency_stop()
        self.bg_executor.cancel_all()
        self.task_runner.cancel_all()
        self.running = False
        self.current_stage = None
        self.events.publish("emergency_stop", {}, source="assistant")
        self._emit("state")

    def clear_conversation(self) -> None:
        self.turns = []
        self.timeline = []
        self.outcome_time = None
        self.last_verified_event = ""
        self.last_error = ""
        self.context.clear_session()
        self._emit("state")

    def set_preference(self, key: str, value: str) -> None:
        if key == "preferred_language":
            self.language = value
        elif key == "personality_mode":
            self.mode = value
        elif key == "control_mode":
            self.control_mode = value.lower() if value.lower() in ("assistant", "operator", "autonomous") else "operator"
        elif key == "execution_mode":
            self.execution_mode = parse_execution_mode(value).value
        elif key == "direct_apps":
            self.direct_apps = value == "1"
        elif key == "auto_open":
            self.auto_open = value == "1"
        elif key == "use_notes":
            self.use_notes = value == "1"
        elif key == "use_ollama":
            self.use_ollama = value == "1"
            if self.use_ollama:
                self._refresh_ollama_async()
        elif key == "ollama_model":
            self.ollama_model = value
        elif key == "llm_provider":
            self.llm_provider = value if value in ("ollama", "gemini", "openai") else "ollama"
        elif key == "cloud_model":
            self.cloud_model = value
        elif key == "active_project":
            self.project = value
            self.selected_file = None
        elif key == "mic_device":
            self.voice_engine.set_input_device(value)
        elif key == "resource_profile":
            self.perf.set_profile(value)
        elif key == "screen_awareness":
            self.screen.set_enabled(value == "1")
        elif key == "proactive_enabled":
            self.proactive.configure(enabled=value == "1")
        elif key == "focus_mode":
            self.proactive.configure(focus_mode=value == "1")
        elif key == "user_name":
            self.personality.configure(user_name=value, tone=self.personality.tone, response_length=self.personality.response_length, greeting_enabled=self.personality.greeting_enabled)
        elif key == "personality_tone":
            self.personality.configure(user_name=self.personality.user_name, tone=value, response_length=self.personality.response_length, greeting_enabled=self.personality.greeting_enabled)
        elif key == "response_length":
            self.personality.configure(user_name=self.personality.user_name, tone=self.personality.tone, response_length=value, greeting_enabled=self.personality.greeting_enabled)
        elif key == "greeting_enabled":
            self.personality.configure(user_name=self.personality.user_name, tone=self.personality.tone, response_length=self.personality.response_length, greeting_enabled=value == "1")
        self.store.set_preference(key, value)
        self._emit("state")

    def submit_command(self, raw_text: str, source: str = "typed") -> dict[str, Any]:
        query = clean(raw_text)
        if not query:
            return {"accepted": False, "reason": "Empty command"}
        if self.running:
            return {"accepted": False, "reason": "A workflow is already running."}
        threading.Thread(target=self._execute_query, args=(query, source), daemon=True).start()
        return {"accepted": True}

    def _speak(self, text: str, failed: bool, lang: str) -> None:
        summary = self.personality.spoken_summary(text, failed=failed, language=lang)
        if summary:
            self._emit("speak", {"text": summary, "lang": lang})

    def _execute_query(self, query: str, source: str) -> None:
        with self._lock:
            self.running = True
            self.cancelled = False
            self._active_cancel.reset()
            self.active_mission_query = redact_secrets(query)
            self.active_step_index = 0
            self.progress_fraction = 0.0
            self.last_run_failed = False
            self.last_error = ""
            self.timeline = []
        t_cmd_start = time.perf_counter()
        self._add_turn("You", query, badge="VOICE" if source == "voice" else None)
        self._set_stage(PipelineStage.TEXT_NORMALIZATION)

        norm, intents = parse_intents(
            query,
            store=self.store,
            awaiting_confirmation=self._review is not None,
            active_topic=self.context.active_lesson_topic,
        )
        lang = self.personality.resolved_language(self.language, norm)

        self._set_stage(PipelineStage.INTENT_CLASSIFICATION)
        self._set_stage(PipelineStage.CONTEXT_RESOLUTION)
        proj_path = self.project if (self.project and Path(self.project).is_dir()) else None
        self._set_stage(PipelineStage.TASK_PLANNING)
        plan = build_plan(query, intents, self.context, proj_path, self.store)
        self.active_plan = plan
        total = max(1, len(plan.steps))
        last_reply = ""
        failed = False

        try:
            for idx, step in enumerate(plan.steps):
                if self.cancelled:
                    raise MitraProblem("Cancelled by user.")
                self.active_step_index = idx
                self.progress_fraction = idx / total
                self._set_stage(PipelineStage.SECURITY_VERIFICATION)

                if step.risk == RiskLevel.BLOCKED:
                    raise MitraProblem(step.detail)

                # Enforce 3 Computer Control Modes (never bypasses security_engine!)
                _SIDE_EFFECT_ACTIONS = {
                    "openApp", "openFolder", "openInBrowser", "openInApp", "browserAction",
                    "volume", "mediaControl", "showDesktop", "createFolder", "createDocument",
                    "organizeFolder", "undoMoves", "undoCodeEdit", "runProjectCommand",
                    "navigateMenu", "assignTask", "whatsAppOpenAndPrepare", "whatsAppSendApproved",
                    "lockComputer", "powerAction", "takeScreenshot", "openPrevious", "closeApp", "switchWindow",
                }
                if self.control_mode == "assistant" and step.action in _SIDE_EFFECT_ACTIONS:
                    hint = (
                        f"Assistant Mode is active (read/suggest only). I did not execute '{step.title}'. "
                        "Switch to Operator Mode or Autonomous Mode in Settings (or top bar) to let me operate your PC."
                    )
                    last_reply = hint
                    self._add_turn("Mitra", hint, badge="SUGGESTED")
                    self.timeline.append(f"Suggested · {step.title}")
                    self._emit("state")
                    continue
                if self.control_mode == "operator" and step.action == "assignTask":
                    approved_auto, _ = self._request_approval(
                        title="Autonomous Task (Operator Mode)",
                        detail=f"You are in Operator Mode. Approve queuing this multi-step autonomous task?\n\nGoal: {step.data.get('goal', '')}\n\n(Tip: Switch to Autonomous Mode to queue multi-step plans directly.)",
                        approve_label="Approve & Queue",
                        action="assignTask",
                        args=dict(step.data),
                    )
                    if not approved_auto:
                        self.timeline.append(f"Declined · {step.title}")
                        raise MitraProblem(f"Declined autonomous task: {step.title}")

                # Enforce API-first Background Execution policy (no silent switch to visible WhatsApp!)
                if step.action == "openApp" and str(step.data.get("name", "")).lower() == "whatsapp":
                    if any(s.action in ("whatsAppOpenAndPrepare", "whatsAppSendApproved") for s in plan.steps):
                        # Skip launching visible WhatsApp window upfront; API connector runs silently first
                        if self.whatsapp.is_connected() or self.execution_mode != "interactive":
                            self.timeline.append("Background-first · skipped visible WhatsApp launch")
                            self.progress_fraction = (idx + 1) / total
                            continue
                resolved_app = None
                std_app = False
                if step.action == "openApp":
                    resolved_app = automation.resolve_app(step.data["name"])
                    std_app = bool(resolved_app.get("standard"))

                if needs_user_approval(step, self.direct_apps, self.auto_open, std_app):
                    approved, edits = self._prompt_step_approval(step, lang)
                    if not approved:
                        self.timeline.append(f"Declined · {step.title}")
                        raise MitraProblem(f"Declined: {step.title}")
                else:
                    edits = {}

                self._set_stage(PipelineStage.NATIVE_EXECUTION)
                reply, badge, nav_page = self._run_step(step, norm, lang, resolved_app, edits)
                self._set_stage(PipelineStage.RESULT_VERIFICATION)

                if reply:
                    last_reply = reply
                    self._add_turn(
                        "Mitra Study" if badge == "STUDY" else ("Result" if badge == "VERIFIED" else "Mitra"),
                        reply,
                        badge=badge,
                    )
                self.timeline.append(f"Verified · {step.title}")
                self.last_verified_event = f"{step.title} completed."
                self.store.audit(f"OK  {step.title} — {query[:80]}")
                self.context.record_execution(
                    step.action,
                    str(step.data.get("browser") or step.data.get("app") or step.data.get("name") or step.data.get("target") or step.title),
                    "ok",
                    reply[:200],
                    self.store,
                )
                self.progress_fraction = (idx + 1) / total
                if nav_page:
                    self._emit("navigate", {"page": nav_page})
                self._emit("state")

        except MitraProblem as exc:
            failed = True
            self.last_run_failed = True
            self.last_error = exc.message
            last_reply = exc.message
            self.timeline.append(f"Stopped · {exc.message[:100]}")
            self._add_turn("Notice", exc.message, badge="ERROR")
            self.store.audit(f"ERR {query[:60]} — {exc.message[:120]}")
            self.context.record_execution("error", query[:60], "error", exc.message[:200], self.store)
        except Exception as exc:
            failed = True
            self.last_run_failed = True
            msg = str(exc) or "Unexpected error."
            self.last_error = msg
            last_reply = msg
            self._add_turn("Notice", msg, badge="ERROR")
            self.store.audit(f"ERR {query[:60]} — {msg[:120]}")
        finally:
            self.running = False
            self.outcome_time = time.time()
            self.perf.record_latency("command", (time.perf_counter() - t_cmd_start) * 1000.0)
            self._set_stage(PipelineStage.VOICE_RESPONSE)
            if last_reply:
                self._speak(last_reply, failed=failed, lang=lang)
            self.current_stage = None
            self._emit("state")

    def _prompt_step_approval(self, step: PlannedStep, lang: str) -> tuple[bool, dict[str, Any]]:
        d = step.data
        if step.action == "powerAction":
            act = str(d.get("action") or "sleep")
            return self._request_approval(
                title=f"Confirm {act.title()}",
                detail=f"Are you sure you want to {act} this Windows PC? Active unsaved work may be interrupted.",
                approve_label=f"Confirm {act.title()}",
                action="powerAction",
                args={"action": act},
            )
        if step.action == "whatsAppSendApproved":
            contact = d["contact"]
            msg = d["message"]
            prompt = self.personality.whatsapp_prompt(contact, msg, lang)
            return self._request_approval(
                title="Confirm WhatsApp Message",
                detail=f"{prompt}\n\nNote: On Windows, MITRA opens WhatsApp with the message pre-filled / copied to clipboard so you can verify the recipient and press Send yourself.",
                approve_label="Open WhatsApp Draft",
                whatsapp_recipient=contact,
                whatsapp_message=msg,
            )
        if step.action == "reminder":
            title = d.get("title") or "Follow up"
            due = automation.parse_due_datetime(d.get("whenText", ""))
            return self._request_approval(
                title="Create Local Reminder",
                detail="MITRA will save this reminder in local SQLite and show a Windows notification when due.",
                approve_label="Save Reminder",
                reminder=True,
                reminder_title=title,
                reminder_due=due.strftime("%Y-%m-%dT%H:%M"),
            )
        if step.action == "organizeFolder":
            folder = automation.resolve_folder_path(d.get("folder", "downloads"))
            moves = automation.propose_organize_folder(folder)
            if not moves:
                return True, {"moves": []}
            preview = "\n".join(f"• {Path(m['source']).name} → {m['group']}\\" for m in moves[:25])
            if len(moves) > 25:
                preview += f"\n…and {len(moves) - 25} more."
            return self._request_approval(
                title=f"Organize {folder.name} ({len(moves)} files)",
                detail=preview + "\n\nMoves are non-destructive and can be undone in this session.",
                approve_label="Move Files",
            )
        if step.action == "createDocument":
            folder = self._resolve_doc_folder(d.get("folderHint"))
            name = d.get("name") or f"mitra-note-{datetime.now().strftime('%Y%m%d-%H%M')}.md"
            return self._request_approval(
                title="Create Document",
                detail=f"Create file:\n{folder / name}\n\nInitial content: {d.get('content') or '(empty note header)'}",
                approve_label="Create File",
            )
        if step.action == "readFile":
            target = d.get("target") or (Path(self.selected_file).name if self.selected_file else "(selected file)")
            return self._request_approval(
                title="Inspect Local File",
                detail=f"Read {target} inside your selected project?",
                approve_label="Inspect File",
            )
        if step.action == "readScreen":
            return self._request_approval(
                title="Read Screen Text (Local OCR)",
                detail="Capture one frame of your primary display in memory and run local Windows.Media.Ocr. No image is saved or uploaded.",
                approve_label="Read Screen",
            )
        if step.action == "takeScreenshot":
            return self._request_approval(
                title="Save Screenshot to Desktop",
                detail="Capture your primary display and save a PNG file to your Desktop folder.",
                approve_label="Save Screenshot",
            )
        if step.action == "runProjectCommand":
            hint = d.get("command") or ("selected file syntax check" if self.selected_file else "npm test")
            return self._request_approval(
                title="Run Project Check",
                detail=f"Project: {self.project or '(none)'}\nCommand: {hint}\nTimeout: 45 seconds.",
                approve_label="Run Check",
            )
        return self._request_approval(title=step.title, detail=step.detail, approve_label="Approve")

    def _resolve_doc_folder(self, hint: str | None) -> Path:
        if hint == "project" and self.project and Path(self.project).is_dir():
            return Path(self.project)
        return Path.home() / "Documents"

    def _run_step(
        self,
        step: PlannedStep,
        norm: dict[str, Any],
        lang: str,
        resolved_app: dict[str, Any] | None,
        edits: dict[str, Any],
    ) -> tuple[str, str | None, str | None]:
        k, d = step.action, step.data

        if k == "wakeGreeting":
            return self.personality.wake_greeting(self.mode, lang), None, None
        if k == "howAreYou":
            return self.personality.status_reply(self.mode, lang), None, None
        if k == "help":
            return self.personality.capabilities_summary(lang), None, None
        if k == "diagnostics":
            t = automation.telemetry_snapshot()
            p = automation.permissions_snapshot()
            msg = f"{t['report']}\nOCR: {'Ready' if p['windowsOcr'] else 'Unavailable'} • Startup: {'On' if p['startupEnabled'] else 'Off'}"
            return msg, "VERIFIED", None
        if k == "stop":
            self.stop()
            return "Stopped.", None, None
        if k == "respond":
            return d.get("text", ""), None, None
        if k == "openYouTube":
            msg = automation.open_youtube()
            return msg, "VERIFIED", None
        if k == "openInBrowser":
            browser = d.get("browser")
            msg = automation.open_url_in_browser(d["url"], browser, incognito=bool(d.get("incognito")))
            if browser:
                self.context.last_opened_app = browser
            return msg, "VERIFIED", None
        if k == "browserAction":
            browser = d.get("browser")
            msg = automation.browser_action(d["action"], browser)
            if browser:
                self.context.last_opened_app = browser
            return msg, "VERIFIED", None
        if k == "openInApp":
            raw_target = str(d.get("target", ""))
            app_name = str(d.get("app", ""))
            try:
                path = automation.resolve_folder_path(raw_target)
            except MitraProblem:
                cand = Path(raw_target)
                if not cand.is_absolute() and self.project and Path(self.project).is_dir():
                    cand = Path(self.project) / raw_target
                if not cand.exists():
                    raise MitraProblem(f"Couldn’t find folder or file '{d.get('targetLabel') or raw_target}'. Save it as a project alias in Memory first.")
                if cand.is_file() and not self.store.allowed_path(str(cand)):
                    raise MitraProblem("Refusing to open potentially sensitive file.")
                path = cand.resolve()
            msg = automation.open_path_in_app(path, app_name)
            self.context.last_opened_app = app_name
            if path.is_dir():
                self.context.last_folder = str(path)
            return msg, "VERIFIED", None
        if k == "openApp":
            target = resolved_app or automation.resolve_app(d["name"])
            msg = automation.launch_app(target)
            self.context.last_opened_app = target["name"]
            friendly = self.personality.app_opening(target["name"], self.mode, lang, completed=True)
            return f"{friendly} ({msg})", "VERIFIED", None
        if k == "closeApp":
            name = d.get("name")
            if not name:
                raise MitraProblem("Tell me which app to close.")
            return automation.close_app(name), "VERIFIED", None
        if k == "switchWindow":
            return automation.switch_window(d.get("name")), "VERIFIED", None
        if k == "openFolder":
            label, path = automation.open_folder(d["target"])
            self.context.last_folder = str(path)
            return f"{self.personality.folder_opened(label, lang)} ({path})", "VERIFIED", None
        if k == "searchFiles":
            proj = Path(self.project) if self.project and Path(self.project).is_dir() else None
            hits = automation.search_files(d.get("query", ""), d.get("folderHint"), proj)
            if not hits:
                return f"No files matched '{d.get('query', '')}'.", None, None
            listing = "\n".join(f"• {h}" for h in hits[:15])
            return f"Found {len(hits)} match(es):\n{listing}", "VERIFIED", None
        if k == "readFile":
            if not self.project or not Path(self.project).is_dir():
                raise MitraProblem("Choose a project folder in Workspace first.")
            root = Path(self.project)
            target_path = Path(d["target"]) if d.get("target") else (Path(self.selected_file) if self.selected_file else None)
            if target_path and not target_path.is_absolute():
                target_path = root / target_path
            if not target_path:
                raise MitraProblem("Select a file in Workspace or specify its filename.")
            content = automation.read_workspace_file(target_path, root)
            preview = content[:1800] + ("\n…(truncated)" if len(content) > 1800 else "")
            return f"File: {target_path.name}\n\n```\n{preview}\n```", "VERIFIED", None
        if k == "createDocument":
            folder = self._resolve_doc_folder(d.get("folderHint"))
            folder.mkdir(parents=True, exist_ok=True)
            name = d.get("name") or f"mitra-note-{datetime.now().strftime('%Y%m%d-%H%M')}.md"
            safe_name = Path(name).name
            dest = folder / safe_name
            if dest.exists():
                raise MitraProblem(f"{safe_name} already exists. Nothing overwritten.")
            body = d.get("content") or f"# {Path(safe_name).stem}\n\nCreated by MITRA on {datetime.now().strftime('%Y-%m-%d %H:%M')}.\n"
            dest.write_text(body, encoding="utf-8")
            return f"Created {dest}", "VERIFIED", None
        if k == "organizeFolder":
            folder = automation.resolve_folder_path(d.get("folder", "downloads"))
            moves = automation.propose_organize_folder(folder)
            if not moves:
                return f"{folder.name} is already organized (no matching loose files).", None, None
            undo_entries = automation.apply_file_moves(moves)
            self.undo_moves_stack.append(undo_entries)
            return f"Organized {len(undo_entries)} file(s) inside {folder.name}. You can undo this in Workspace.", "VERIFIED", None
        if k == "undoMoves":
            if not self.undo_moves_stack:
                raise MitraProblem("No file moves from this session to undo.")
            last = self.undo_moves_stack.pop()
            restored = automation.apply_file_moves(last)
            return f"Restored {len(restored)} file(s) to their original locations.", "VERIFIED", None
        if k == "undoCodeEdit":
            if not self.code_restore:
                raise MitraProblem("No code edit backup available to restore.")
            p = Path(self.code_restore["path"])
            p.write_text(self.code_restore["content"], encoding="utf-8")
            self.code_restore = None
            return f"Restored previous contents of {p.name}.", "VERIFIED", None
        if k == "runProjectCommand":
            if not self.project or not Path(self.project).is_dir():
                raise MitraProblem("Choose a project folder in Workspace first.")
            sel = Path(self.selected_file) if self.selected_file else None
            out = automation.run_project_check(Path(self.project), sel, d.get("command"))
            return out, "VERIFIED", None
        if k == "navigateMenu":
            msg = uia_tools.navigate_menu(list(d.get("path") or []), d.get("app"))
            return msg, "VERIFIED", None
        if k == "assignTask":
            goal = clean(d.get("goal") or "")
            title = goal[:60] + ("…" if len(goal) > 60 else "")
            task = self.task_runner.enqueue(title=title, goal=goal)
            return f"Queued autonomous task #{task['id']}: \"{task['title']}\". Track live progress in ACTIVE TASK / Automation.", "VERIFIED", None
        if k == "whatsAppOpenAndPrepare":
            self.context.last_contact = d["contact"]
            if self.whatsapp.is_connected():
                matches, st = self.whatsapp.resolve_recipient(d["contact"])
                if st == "ambiguous":
                    opts = ", ".join(f"{m['displayName']} ({m['address']})" for m in matches)
                    return f"Multiple contacts matched '{d['contact']}': {opts}. Please specify which contact.", None, None
                if st == "unique_mapping" or st == "exact_phone":
                    return f"Prepared background WhatsApp Business API message for {matches[0]['displayName']} ({matches[0]['address']}).", "VERIFIED", None
                return f"WhatsApp Business API is connected, but no approved phone mapping exists for '{d['contact']}'. Add it in Settings → Connected Applications.", None, None
            if self.execution_mode == "background_only":
                return (
                    "WhatsApp Business API is not connected (Meta provides no official personal-account API), "
                    "and Execution Mode is BACKGROUND ONLY — so no visible WhatsApp window was opened."
                ), "ERROR", None
            if self.execution_mode == "background_first":
                return (
                    "No official WhatsApp Business API account is connected (personal WhatsApp has no official background API). "
                    "Prepared draft only — I will ask permission before opening any visible window."
                ), None, None
            msg = automation.prepare_whatsapp_draft(d["contact"], d.get("message"))
            return msg, "VERIFIED", None
        if k == "whatsAppSendApproved":
            avail = [ExecutionStrategy.OFFICIAL_API] if self.whatsapp.is_connected() else [ExecutionStrategy.VISIBLE_AUTOMATION]
            decision = ExecutionRouter.select(
                avail,
                mode=self.execution_mode,
                visible_approved=(self.execution_mode == "interactive"),
                operation_label=f"WhatsApp message to {d['contact']}",
            )
            if decision.strategy == ExecutionStrategy.OFFICIAL_API:
                matches, st = self.whatsapp.resolve_recipient(d["contact"])
                if st == "ambiguous":
                    opts = ", ".join(f"{m['displayName']} ({m['address']})" for m in matches)
                    raise MitraProblem(f"Multiple contacts match '{d['contact']}': {opts}. Please clarify before sending.")
                if st == "not_found":
                    raise MitraProblem(f"No approved phone mapping found for '{d['contact']}'. Add it in Settings → Connected Applications.")
                res = self.whatsapp.send_message(matches[0]["address"], d["message"])
                if not res.ok:
                    raise MitraProblem(res.summary)
                return res.summary, "VERIFIED", None
            if not decision.allowed:
                if decision.needs_visible_consent:
                    ok_vis, _ = self._request_approval(
                        title="No Background API — Allow Visible WhatsApp Draft?",
                        detail=f"{decision.reason}\n\nRecipient: {d['contact']}\nMessage: {d['message']}",
                        approve_label="Open Visible Draft",
                        whatsapp_recipient=d["contact"],
                        whatsapp_message=d["message"],
                        action="whatsapp_visible_fallback",
                        args={"contact": d["contact"], "message": d["message"]},
                    )
                    if not ok_vis:
                        return "Cancelled — no visible window was opened.", None, None
                    msg = automation.handoff_whatsapp_message(d["contact"], d["message"])
                    return f"{self.personality.whatsapp_sent(d['contact'], lang)}\n{msg}", "VERIFIED", None
                raise MitraProblem(decision.reason)
            msg = automation.handoff_whatsapp_message(d["contact"], d["message"])
            return f"{self.personality.whatsapp_sent(d['contact'], lang)}\n{msg}", "VERIFIED", None
        if k == "checkEmails":
            res = self.gmail.search_emails("") if self.gmail.is_connected() else self.outlook.search_emails("")
            return res.summary, "VERIFIED" if res.ok else None, None
        if k == "listCalendar":
            res = self.calendar.list_events()
            return res.summary, "VERIFIED" if res.ok else None, None
        if k == "listGitHubRepos":
            res = self.github.list_repos()
            if not res.ok:
                return res.summary, None, None
            names = ", ".join(r["name"] for r in (res.data.get("repos") or [])[:8])
            return f"{res.summary}\n{names}" if names else res.summary, "VERIFIED", None
        if k == "clarifyWhatsApp":
            return "Who should I message on WhatsApp, and what exact text should I prepare?", None, None
        if k == "reminder":
            title = clean(edits.get("reminderTitle") or d.get("title") or "Follow up")
            due_str = edits.get("reminderDue") or automation.parse_due_datetime(d.get("whenText", "")).strftime("%Y-%m-%dT%H:%M")
            saved = self.store.save_reminder(title, due_str)
            return f"Reminder saved: \"{saved['title']}\" at {due_str.replace('T', ' ')}.", "VERIFIED", None
        if k == "readScreen":
            text = automation.read_screen_ocr()
            return f"Screen OCR result:\n{text[:2400]}", "VERIFIED", None
        if k == "takeScreenshot":
            path = automation.take_screenshot()
            return f"Screenshot saved to {path}", "VERIFIED", None
        if k == "volume":
            return automation.adjust_volume(d["action"], d.get("level")), "VERIFIED", None
        if k == "saveProject":
            resolved = self.store.resolve_safe_directory(d["path"])
            if not resolved:
                raise MitraProblem(f"Directory '{d['path']}' does not exist inside your user folder.")
            self.store.save_project(d["alias"], str(resolved))
            return f"Saved '{d['alias']}' → {resolved}", "VERIFIED", None
        if k == "saveAlias":
            self.store.save_alias(d["phrase"], d["command"])
            return f"Saved shortcut: \"{d['phrase']}\" → {d['command']}", "VERIFIED", None
        if k == "saveMemory":
            self.store.save_note(d["text"])
            cat = MemoryCategory.PREFERENCE.value if "prefer" in d["text"].lower() else MemoryCategory.LONG_TERM_FACT.value
            self.memory.remember(d["text"], category=cat, source="user", confirmed=True)
            return f"Remembered: {d['text']}", "VERIFIED", None
        if k == "forgetMemory":
            count = self.memory.forget_matching(d.get("query", ""))
            # Also remove matching legacy notes
            q_low = (d.get("query") or "").lower()
            for n in self.store.notes():
                if any(tok in n["text"].lower() for tok in q_low.split() if len(tok) >= 4):
                    self.store.forget_note(n["id"])
            return f"Removed {count} matching memory record(s) and derived index entries.", "VERIFIED", None
        if k == "tellTime":
            return self.intelligence.quick_time_reply(lang), "VERIFIED", None
        if k == "systemStatus":
            tel = automation.telemetry_snapshot()
            focus = d.get("focus", "all")
            batt = tel.get("batteryPercent")
            batt_txt = f"{batt}% ({tel.get('powerSourceLabel', 'Battery')})" if batt is not None else "AC Power (no battery reported)"
            if focus == "battery":
                reply = f"మీ laptop battery {batt_txt}." if lang == "Telugu" else f"Battery is at {batt_txt}."
            else:
                cpu = tel.get("processCPUPercent", 0)
                used = tel.get("systemUsedGiB", 0)
                total = tel.get("systemTotalGiB", 0)
                disk = tel.get("diskFreeGiB", self.perf.detect_hardware().get("diskFreeGiB", "—"))
                reply = (
                    f"CPU (MITRA): {cpu}%\n"
                    f"RAM: {used} / {total} GiB\n"
                    f"Battery: {batt_txt}\n"
                    f"Disk Free: {disk} GiB"
                )
            return reply, "VERIFIED", None
        if k == "createFolder":
            parent = automation.resolve_folder_path(d.get("parent", "desktop"))
            raw_name = clean(d.get("name") or "New Folder")
            if not raw_name or any(ch in raw_name for ch in '<>:"/\\|?*') or ".." in raw_name:
                raise MitraProblem("Invalid folder name.")
            target = (parent / raw_name).resolve()
            try:
                target.relative_to(parent.resolve())
            except ValueError as exc:
                raise MitraProblem("Folder path escapes approved parent directory.") from exc
            target.mkdir(parents=True, exist_ok=True)
            if not target.is_dir():
                raise MitraProblem(f"Could not create folder: {target}")
            return f"Created folder: {target}", "VERIFIED", None
        if k == "lockComputer":
            return computer_controller.lock_computer(), "VERIFIED", None
        if k == "powerAction":
            return computer_controller.power_action(str(d.get("action") or "sleep")), "VERIFIED", None
        if k == "mediaControl":
            return system_tools.media_control(d.get("action", "play_pause")), "VERIFIED", None
        if k == "showDesktop":
            return system_tools.show_desktop(), "VERIFIED", None
        if k == "explainScreen":
            snap = self.screen.capture(max_layer=4, question=d.get("question", ""), force_allow=True, include_vision=self.use_ollama)
            ctx_txt = self.screen.format_as_untrusted_context(snap)
            self.context.last_screen_summary = f"{snap.foreground_app}: {snap.window_title}"
            self.context.last_screen_ts = time.time()
            target_lang = d.get("language") or lang
            if self.use_ollama and self.models.resolve_model(self.ollama_model):
                try:
                    ans, mdl = self.intelligence.answer_local(
                        query=d.get("question") or "Explain what is visible on my screen and highlight any errors.",
                        model_pref=self.ollama_model,
                        mode=self.mode,
                        language=target_lang,
                        user_name=self.personality.user_name,
                        screen_context=ctx_txt,
                        cancel_token=self._active_cancel,
                    )
                    return ans, f"SCREEN · {mdl}", None
                except Exception:
                    pass
            summary = f"Active app: {snap.foreground_app}\nWindow: {snap.window_title}\nLayer: {snap.layer_used}\n\n{snap.ocr_text[:1800]}"
            return summary, "VERIFIED", None
        if k == "openMemories":
            mems = self.memory.list_all()
            if not mems:
                return "I don't have any saved memories yet. Opening Memory view.", None, "memory"
            listing = "\n".join(f"• [{m['category']}] {m['content']}" for m in mems[:12])
            return f"Saved memories ({len(mems)}):\n{listing}", "VERIFIED", "memory"
        if k == "clearConversation":
            self.clear_conversation()
            return "Conversation cleared.", None, None
        if k == "setLanguage":
            self.set_preference("preferred_language", d["language"])
            return f"Reply language set to {d['language']}.", "VERIFIED", None
        if k == "setPersonality":
            self.set_preference("personality_mode", d["mode"])
            return f"Personality style switched to {d['mode']}.", "VERIFIED", None
        if k == "teach":
            res = Tutor.deliver(
                topic=d["topic"],
                action=d["action"],
                current_step=self.context.active_lesson_step if self.context.active_lesson_topic == d["topic"].split()[0].lower() else 0,
                mode=self.mode,
                language=lang,
                personality=self.personality,
            )
            if res["supported"]:
                self.context.active_lesson_topic = res["resolvedTopic"]
                self.context.active_lesson_step = res["nextStep"]
                self.store.save_learning_progress(res["resolvedTopic"], res["nextStep"], False)
            return res["reply"], "STUDY", None

        # Level 3: Local Ollama reasoning (NEVER falls back silently to cloud APIs)
        q_text = d.get("query") or norm["original"]
        if self.use_ollama and self.models.resolve_model(self.ollama_model):
            try:
                hist = [
                    {"role": "assistant" if t["author"] != "You" else "user", "content": t["text"]}
                    for t in self.turns[-8:-1]
                ]
                streamed_buf: list[str] = []

                def _on_tok(tok: str) -> None:
                    streamed_buf.append(tok)
                    self._emit_fast("ai_token", {"token": tok, "text": "".join(streamed_buf)})

                ans, chosen = self.intelligence.answer_local(
                    query=q_text,
                    model_pref=self.ollama_model,
                    mode=self.mode,
                    language=lang,
                    user_name=self.personality.user_name,
                    history=hist,
                    cancel_token=self._active_cancel,
                    on_token=_on_tok,
                )
                return ans, f"OLLAMA · {chosen}", None
            except Exception as exc:
                return f"Local Ollama call failed ({redact_secrets(str(exc))}).\n\n{self.personality.unsupported_reply(q_text, self.mode, lang)}", None, None
        return self.personality.unsupported_reply(q_text, self.mode, lang), None, None

    def snapshot(self) -> dict[str, Any]:
        proj_files = []
        if self.project and Path(self.project).is_dir():
            proj_files = automation.list_workspace_files(Path(self.project), limit=200)
        return {
            "turns": self.turns,
            "running": self.running,
            "currentStage": self.current_stage,
            "allStages": ALL_PIPELINE_STAGES,
            "activePlan": self.active_plan.to_dict() if self.active_plan else None,
            "activeStepIndex": self.active_step_index,
            "activeMissionQuery": self.active_mission_query,
            "progressFraction": round(self.progress_fraction, 3),
            "outcomeTime": self.outcome_time,
            "lastRunFailed": self.last_run_failed,
            "lastVerifiedEvent": self.last_verified_event,
            "lastError": self.last_error,
            "timeline": self.timeline[-30:],
            "review": self._review,
            "project": self.project,
            "projectName": Path(self.project).name if self.project else "",
            "selectedFile": self.selected_file,
            "files": proj_files,
            "undoMovesCount": len(self.undo_moves_stack),
            "hasCodeRestore": self.code_restore is not None,
            "language": self.language,
            "mode": self.mode,
            "controlMode": self.control_mode,
            "executionMode": self.execution_mode,
            "connections": self.connections.list_connections(),
            "contactMappings": self.connections.list_contacts(),
            "connectorOps": self.connections.recent_operations(limit=20),
            "backgroundJobs": self.bg_executor.list_jobs(20),
            "headlessBrowser": self.headless_browser.status(),
            "directApps": self.direct_apps,
            "autoOpen": self.auto_open,
            "useNotes": self.use_notes,
            "useOllama": self.use_ollama,
            "ollamaModel": self.ollama_model,
            "llmProvider": self.llm_provider,
            "cloudModel": self.cloud_model,
            "apiKeys": secrets_store.status_snapshot(),
            "ollama": self._ollama_info,
            "voiceEngine": self.voice_engine.snapshot(),
            "tasks": self.store.list_tasks(30),
            "context": self.context.snapshot(),
            "notes": self.store.notes(),
            "memories": self.memory.list_all()[:100],
            "memoryStatus": self.memory.status(),
            "suggestedPreferences": self.feedback.suggested_preferences(),
            "screenAwareness": self.screen.status(),
            "proactive": self.proactive.status(),
            "modelManager": self.models.snapshot(),
            "performance": self.perf.metrics_snapshot(),
            "hardware": self.perf.detect_hardware(),
            "approvalHistory": self.approvals.history(25),
            "userName": self.personality.user_name,
            "personalityTone": self.personality.tone,
            "responseLength": self.personality.response_length,
            "projects": self.store.projects(),
            "aliases": self.store.aliases(),
            "audit": self.store.history(),
            "learningRecords": self.store.learning_progress(),
            "reminders": self.store.reminders(),
            "version": "7.0",
            "schemaVersion": self.store.schema_version(),
        }
