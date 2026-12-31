"""TaskPlanner and PermissionEngine ported from core/TaskPlanner.swift and core/PermissionEngine.swift."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from .context_engine import ContextEngine
from .core import RiskLevel
from .intent_engine import Intent
from .store import Store


@dataclass
class PlannedStep:
    action: str
    data: dict[str, Any]
    title: str
    detail: str
    risk: RiskLevel
    requires_approval: bool
    cancellable: bool
    verification_rule: str
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "action": self.action,
            "title": self.title,
            "detail": self.detail,
            "risk": self.risk.label,
            "requiresApproval": self.requires_approval,
            "cancellable": self.cancellable,
            "verificationRule": self.verification_rule,
        }


@dataclass
class TaskPlan:
    query: str
    steps: list[PlannedStep]

    @property
    def max_risk(self) -> RiskLevel:
        return max((s.risk for s in self.steps), default=RiskLevel.LOW)

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "maxRisk": self.max_risk.label,
            "steps": [s.to_dict() for s in self.steps],
        }


def needs_user_approval(step: PlannedStep, direct_apps: bool, auto_open: bool, standard_app: bool = False) -> bool:
    if step.risk == RiskLevel.BLOCKED:
        return False
    if step.requires_approval:
        return True
    if step.action == "openApp":
        return not (direct_apps and standard_app)
    if step.action == "openFolder":
        return not auto_open
    return step.risk >= RiskLevel.HIGH


def _steps_for_intent(intent: Intent) -> list[PlannedStep]:
    k, d = intent.kind, intent.data
    if k == "wakeGreeting":
        return [PlannedStep("wakeGreeting", d, "Wake response", "Respond to wake greeting", RiskLevel.LOW, False, True, "Greeting delivered")]
    if k == "howAreYou":
        return [PlannedStep("howAreYou", d, "Status reply", "Respond with Mitra Core status", RiskLevel.LOW, False, True, "Status replied")]
    if k == "help":
        return [PlannedStep("help", d, "List capabilities", "Show supported Mitra Core actions", RiskLevel.LOW, False, True, "Capabilities listed")]
    if k == "diagnostics":
        return [PlannedStep("diagnostics", d, "Check system & readiness", "Inspect Windows hardware, voice, and automation readiness", RiskLevel.LOW, False, True, "Diagnostics reported")]
    if k == "stop":
        return [PlannedStep("stop", d, "Stop active workflow", "Cancel current operation", RiskLevel.LOW, False, False, "Stopped")]
    if k in ("affirm", "deny"):
        return [PlannedStep("respond", {"text": "No action is currently awaiting confirmation."}, "No pending confirmation", "Inform user", RiskLevel.LOW, False, False, "Notified")]
    if k == "negatedInstruction":
        return [PlannedStep("respond", {"text": "Okay, I won’t run that."}, "Negative instruction ignored", "No desktop action taken", RiskLevel.LOW, False, False, "No side effect")]
    if k == "openYouTube":
        return [PlannedStep("openYouTube", d, "Open YouTube", "Open YouTube in your default browser", RiskLevel.LOW, False, True, "Browser accepted the URL")]
    if k == "openInBrowser":
        browser = d.get("browser") or "default browser"
        label = d.get("label") or d.get("url", "link")
        if d.get("query"):
            title = f"Search '{d['query']}' on {d.get('site') or label} in {browser}"
        else:
            inc = " (incognito)" if d.get("incognito") else ""
            title = f"Open {label} in {browser}{inc}"
        return [PlannedStep("openInBrowser", d, title, f"Open {d.get('url', '')} in {browser}", RiskLevel.LOW, False, True, "Browser accepted the URL")]
    if k == "browserAction":
        act_labels = {
            "new_tab": "New tab",
            "incognito": "Incognito window",
            "close_tab": "Close tab",
            "reopen_tab": "Reopen closed tab",
        }
        act_label = act_labels.get(d.get("action", ""), d.get("action", "Browser action"))
        browser = d.get("browser") or "active browser"
        return [PlannedStep("browserAction", d, f"{act_label} in {browser}", f"Perform {act_label.lower()} in {browser}", RiskLevel.LOW, False, True, "Browser action executed")]
    if k == "openInApp":
        app = d.get("app", "app")
        target = d.get("targetLabel") or d.get("target", "")
        return [PlannedStep("openInApp", d, f"Open {target} in {app}", f"Launch {app} with {d.get('target', '')}", RiskLevel.LOW, False, True, "App launched with target path")]
    if k == "openApp":
        name = d["name"]
        return [PlannedStep("openApp", d, f"Open {name}", f"Resolve and launch {name}", RiskLevel.LOW, False, True, "Process or window confirmed")]
    if k == "closeApp":
        name = d.get("name") or "active app"
        return [PlannedStep("closeApp", d, f"Close {name}", "Send clean WM_CLOSE request", RiskLevel.MEDIUM, True, True, "Application exit verified")]
    if k == "switchWindow":
        return [PlannedStep("switchWindow", d, "Switch window", "Bring target Windows window to front", RiskLevel.LOW, False, True, "Window focus verified")]
    if k == "openFolder":
        target = d["target"]
        return [PlannedStep("openFolder", d, "Open folder", f"Open {target} in File Explorer", RiskLevel.LOW, False, True, "File Explorer opened")]
    if k == "searchFiles":
        return [PlannedStep("searchFiles", d, "Search files", f"Search for {d.get('query', '')}", RiskLevel.LOW, False, True, "Directory search completed")]
    if k == "readFile":
        return [PlannedStep("readFile", d, "Inspect file", "Read permitted file safely", RiskLevel.MEDIUM, True, True, "File read verified")]
    if k == "createDocument":
        return [PlannedStep("createDocument", d, "Create document", "Preview and create document", RiskLevel.HIGH, True, True, "File written and verified")]
    if k == "organizeFolder":
        return [PlannedStep("organizeFolder", d, f"Organize {d.get('folder', 'folder')}", "Preview and move files by type", RiskLevel.MEDIUM, True, True, "Moves verified with undo log")]
    if k == "undoMoves":
        return [PlannedStep("undoMoves", d, "Undo file moves", "Restore files moved in this session", RiskLevel.MEDIUM, True, True, "Files restored")]
    if k == "undoCodeEdit":
        return [PlannedStep("undoCodeEdit", d, "Undo code edit", "Restore previous file contents", RiskLevel.MEDIUM, True, True, "File restored")]
    if k == "runProjectCommand":
        return [PlannedStep("runProjectCommand", d, "Run project check", d.get("command") or "Run syntax or test check", RiskLevel.HIGH, True, True, "Subprocess exit status captured")]
    if k == "navigateMenu":
        path_str = " > ".join(d.get("path") or []) or "List menus"
        return [PlannedStep("navigateMenu", d, f"Navigate menu ({path_str})", "Invoke Windows UI Automation menu path", RiskLevel.MEDIUM, True, True, "UIA menu action verified")]
    if k == "assignTask":
        return [PlannedStep("assignTask", d, "Autonomous Task", str(d.get("goal", ""))[:120], RiskLevel.LOW, False, True, "Queued in background agent worker")]
    if k == "whatsAppWorkflow":
        contact = d["contact"]
        msg = d.get("message")
        steps = [
            PlannedStep("openApp", {"name": "WhatsApp"}, "Open WhatsApp", "Launch WhatsApp Desktop or Web", RiskLevel.LOW, False, True, "WhatsApp launched"),
            PlannedStep("whatsAppOpenAndPrepare", d, f"Prepare {contact}", "Prepare recipient chat & message draft", RiskLevel.MEDIUM, False, True, "Draft prepared"),
        ]
        if msg:
            steps.append(
                PlannedStep("whatsAppSendApproved", d, "Confirm & hand off message", f"Open draft '{msg}' for {contact}", RiskLevel.HIGH, True, True, "User approved message handoff")
            )
        return steps
    if k == "clarifyWhatsApp":
        return [PlannedStep("clarifyWhatsApp", d, "Clarify WhatsApp recipient & message", "Ask user for exact contact and text", RiskLevel.LOW, False, False, "Prompted user")]
    if k == "reminder":
        return [PlannedStep("reminder", d, "Create reminder", "Schedule a local Windows notification", RiskLevel.HIGH, True, True, "Saved to SQLite reminders")]
    if k == "readScreen":
        return [PlannedStep("readScreen", d, "Read screen text", "One-shot local Windows OCR of primary screen", RiskLevel.HIGH, True, True, "OCR text extracted")]
    if k == "takeScreenshot":
        return [PlannedStep("takeScreenshot", d, "Save screenshot", "Capture primary display to Desktop after approval", RiskLevel.HIGH, True, True, "PNG file verified")]
    if k == "volume":
        return [PlannedStep("volume", d, "Adjust volume", "Update Windows master output audio level", RiskLevel.LOW, False, False, "Audio level updated")]
    if k == "saveProject":
        return [PlannedStep("saveProject", d, "Remember project location", f"Verify directory and save '{d.get('alias', '')}'", RiskLevel.HIGH, True, True, "Stored in SQLite")]
    if k == "saveAlias":
        return [PlannedStep("saveAlias", d, "Save command shortcut", f"Map '{d.get('phrase', '')}' to '{d.get('command', '')}'", RiskLevel.MEDIUM, True, True, "Stored in SQLite")]
    if k == "saveMemory":
        return [PlannedStep("saveMemory", d, "Save memory", "Save non-sensitive note in SQLite", RiskLevel.HIGH, True, True, "Saved to SQLite")]
    if k == "openMemories":
        return [PlannedStep("openMemories", d, "Open Memory", "Review local SQLite memory", RiskLevel.LOW, False, False, "Memory view displayed")]
    if k == "forgetMemory":
        return [PlannedStep("forgetMemory", d, "Forget memory", f"Delete memories matching '{d.get('query', '')}'", RiskLevel.LOW, False, False, "Deleted from SQLite and index")]
    if k == "tellTime":
        return [PlannedStep("tellTime", d, "Check current time", "Read local Windows clock", RiskLevel.LOW, False, False, "Local time reported")]
    if k == "checkEmails":
        return [PlannedStep("checkEmails", d, "Check emails (API)", "Search authorized Gmail/Outlook inbox in background", RiskLevel.LOW, False, True, "API response checked")]
    if k == "listCalendar":
        return [PlannedStep("listCalendar", d, "List calendar events (API)", "Read upcoming events via connected Calendar API", RiskLevel.LOW, False, True, "Calendar API checked")]
    if k == "listGitHubRepos":
        return [PlannedStep("listGitHubRepos", d, "List GitHub repos (API)", "Read repositories via connected GitHub API", RiskLevel.LOW, False, True, "GitHub API checked")]
    if k == "systemStatus":
        return [PlannedStep("systemStatus", d, "Inspect system status", "Read live battery, CPU, RAM, and disk telemetry", RiskLevel.LOW, False, False, "Telemetry reported")]
    if k == "createFolder":
        return [PlannedStep("createFolder", d, f"Create folder '{d.get('name', '')}'", f"Create folder inside {d.get('parent', 'desktop')}", RiskLevel.LOW, False, True, "Folder created and verified")]
    if k == "lockComputer":
        return [PlannedStep("lockComputer", d, "Lock PC", "Call Windows LockWorkStation API", RiskLevel.LOW, False, False, "PC locked")]
    if k == "powerAction":
        act = str(d.get("action") or "sleep")
        return [PlannedStep("powerAction", d, f"Power action: {act}", f"Confirm before {act} (may interrupt active work)", RiskLevel.HIGH, True, True, f"User approved {act}")]
    if k == "mediaControl":
        return [PlannedStep("mediaControl", d, "Media control", f"Send media key ({d.get('action', 'play_pause')})", RiskLevel.LOW, False, False, "Media key sent")]
    if k == "showDesktop":
        return [PlannedStep("showDesktop", d, "Show Desktop", "Minimize all visible windows", RiskLevel.LOW, False, False, "Desktop shown")]
    if k == "openPrevious":
        return [PlannedStep("openPrevious", d, "Reopen previous app", "Launch most recently opened app", RiskLevel.LOW, False, True, "App launched")]
    if k == "explainScreen":
        return [PlannedStep("explainScreen", d, "Explain screen context", "Inspect authorized active window via UIA/OCR/optional vision", RiskLevel.HIGH, True, True, "Screen context analyzed safely")]
    if k == "clearConversation":
        return [PlannedStep("clearConversation", d, "Clear conversation", "Reset temporary session context", RiskLevel.LOW, False, False, "Session cleared")]
    if k == "setLanguage":
        return [PlannedStep("setLanguage", d, f"Switch language to {d.get('language')}", "Update reply language preference", RiskLevel.LOW, False, False, "Preference saved")]
    if k == "setPersonality":
        return [PlannedStep("setPersonality", d, f"Switch style to {d.get('mode')}", "Update Mitra personality mode", RiskLevel.LOW, False, False, "Preference saved")]
    if k == "teach":
        return [PlannedStep("teach", d, f"Teach {d.get('topic')}", "Local study curriculum step", RiskLevel.LOW, False, True, "Lesson delivered")]
    if k == "prohibited":
        return [PlannedStep("refuse", d, "Blocked action", d.get("reason", "Blocked"), RiskLevel.BLOCKED, False, False, "Refused safely")]
    return [PlannedStep("unsupported", d, "Outside local capabilities", "Respond transparently or consult optional local Ollama", RiskLevel.LOW, False, False, "Handled cleanly")]


def build_plan(
    query: str,
    intents: list[Intent],
    context: ContextEngine,
    project_root: str | None,
    store: Store | None,
) -> TaskPlan:
    steps: list[PlannedStep] = []
    for raw_intent in intents:
        resolved = context.resolve(raw_intent, project_root, store)
        steps.extend(_steps_for_intent(resolved))
    return TaskPlan(query=query, steps=steps)
