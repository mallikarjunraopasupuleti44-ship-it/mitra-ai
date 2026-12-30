"""Central Tool Registry with strict 3-tier risk classification for the Autonomous Agent."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .. import automation
from ..core import MitraProblem, RiskLevel
from . import browser_tools, doc_tools, system_tools, uia_tools


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, str]
    base_risk: RiskLevel
    handler: Callable[[dict[str, Any], dict[str, Any]], str]
    dynamic_risk: Callable[[dict[str, Any], dict[str, Any]], RiskLevel] | None = None


def _path_risk(args: dict[str, Any], ctx: dict[str, Any], default: RiskLevel) -> RiskLevel:
    raw = str(args.get("path") or args.get("source") or args.get("dest") or "")
    if not raw:
        return default
    try:
        proj = Path(ctx["project"]) if ctx.get("project") else None
        _, inside = doc_tools.resolve_user_path(raw, proj, must_exist=False)
        if not inside:
            return RiskLevel.HIGH
    except Exception:
        return RiskLevel.HIGH
    return default


def _shell_risk(args: dict[str, Any], _ctx: dict[str, Any]) -> RiskLevel:
    cmd = str(args.get("command") or "")
    return RiskLevel.LOW if system_tools.is_allowlisted_command(cmd) else RiskLevel.HIGH


def _proj(ctx: dict[str, Any]) -> Path | None:
    p = ctx.get("project")
    return Path(p) if p and Path(p).is_dir() else None


def build_registry() -> dict[str, ToolSpec]:
    tools = [
        ToolSpec(
            name="open_app",
            description="Open a standard Windows application (e.g. Chrome, Edge, VS Code, Notepad, WhatsApp).",
            parameters={"name": "Application name"},
            base_risk=RiskLevel.LOW,
            handler=lambda a, c: automation.launch_app(automation.resolve_app(str(a.get("name", "")))),
        ),
        ToolSpec(
            name="open_folder",
            description="Open a folder in Windows File Explorer (downloads, documents, desktop, home, project, or absolute path).",
            parameters={"target": "Folder key or path"},
            base_risk=RiskLevel.LOW,
            handler=lambda a, c: f"Opened {automation.open_folder(str(a.get('target', 'downloads')))[1]}",
        ),
        ToolSpec(
            name="web_search",
            description="Search the web for current information and return titles, URLs, and snippets.",
            parameters={"query": "Search query", "max_results": "Optional integer (default 6)"},
            base_risk=RiskLevel.LOW,
            handler=lambda a, c: json.dumps(browser_tools.web_search(str(a.get("query", "")), int(a.get("max_results") or 6)), ensure_ascii=False, indent=2),
        ),
        ToolSpec(
            name="read_webpage",
            description="Read visible text from an http/https webpage.",
            parameters={"url": "Webpage URL"},
            base_risk=RiskLevel.LOW,
            handler=lambda a, c: json.dumps(browser_tools.read_webpage(str(a.get("url", ""))), ensure_ascii=False)[:8000],
        ),
        ToolSpec(
            name="submit_web_form",
            description="Fill and submit a web form in a visible browser window. ALWAYS requires user approval.",
            parameters={"url": "Target URL", "fields": "JSON object of CSS selector -> value", "submit_selector": "Submit button CSS selector"},
            base_risk=RiskLevel.HIGH,
            handler=lambda a, c: browser_tools.fill_and_submit_form(str(a.get("url", "")), dict(a.get("fields") or {}), str(a.get("submit_selector") or "")),
        ),
        ToolSpec(
            name="read_document",
            description="Read a .txt, .md, .csv, .json, .docx, or .pdf document in a trusted folder.",
            parameters={"path": "File path"},
            base_risk=RiskLevel.LOW,
            dynamic_risk=lambda a, c: _path_risk(a, c, RiskLevel.LOW),
            handler=lambda a, c: doc_tools.read_document(str(a.get("path", "")), _proj(c)),
        ),
        ToolSpec(
            name="write_document",
            description="Create or save a .txt, .md, .csv, .json, .docx, or .pdf document (e.g. Desktop/report.md or Desktop/report.docx).",
            parameters={"path": "File path", "content": "Document text/markdown/JSON content", "overwrite": "Optional bool"},
            base_risk=RiskLevel.MEDIUM,
            dynamic_risk=lambda a, c: _path_risk(a, c, RiskLevel.MEDIUM),
            handler=lambda a, c: doc_tools.write_document(str(a.get("path", "")), str(a.get("content", "")), _proj(c), bool(a.get("overwrite", True))),
        ),
        ToolSpec(
            name="delete_file",
            description="Delete a single file. ALWAYS requires explicit user approval.",
            parameters={"path": "File path"},
            base_risk=RiskLevel.HIGH,
            handler=lambda a, c: doc_tools.delete_file_safe(str(a.get("path", "")), _proj(c)),
        ),
        ToolSpec(
            name="create_zip",
            description="Compress a file or folder into a .zip archive.",
            parameters={"source": "Source file or folder", "dest": "Destination .zip path"},
            base_risk=RiskLevel.MEDIUM,
            dynamic_risk=lambda a, c: max(_path_risk({"path": a.get("source")}, c, RiskLevel.MEDIUM), _path_risk({"path": a.get("dest")}, c, RiskLevel.MEDIUM)),
            handler=lambda a, c: doc_tools.create_zip_archive(str(a.get("source", "")), str(a.get("dest", "")), _proj(c)),
        ),
        ToolSpec(
            name="extract_zip",
            description="Extract a .zip archive safely into a destination folder.",
            parameters={"path": "Zip file path", "dest": "Destination folder"},
            base_risk=RiskLevel.MEDIUM,
            dynamic_risk=lambda a, c: _path_risk({"path": a.get("dest")}, c, RiskLevel.MEDIUM),
            handler=lambda a, c: doc_tools.extract_zip_archive(str(a.get("path", "")), str(a.get("dest", "")), _proj(c)),
        ),
        ToolSpec(
            name="organize_downloads",
            description="Organize loose files in Downloads into PDFs/Images/Documents/Archives with undo support.",
            parameters={},
            base_risk=RiskLevel.MEDIUM,
            handler=lambda a, c: _organize_downloads_helper(c),
        ),
        ToolSpec(
            name="adjust_volume",
            description="Adjust Windows master audio volume (up, down, mute, unmute, set).",
            parameters={"action": "up|down|mute|unmute|set", "level": "Optional 0.0-1.0 for set"},
            base_risk=RiskLevel.MEDIUM,
            handler=lambda a, c: automation.adjust_volume(str(a.get("action", "up")), float(a["level"]) if a.get("level") is not None else None),
        ),
        ToolSpec(
            name="set_brightness",
            description="Set Windows laptop display brightness percentage (0-100).",
            parameters={"percent": "Integer 0-100"},
            base_risk=RiskLevel.MEDIUM,
            handler=lambda a, c: system_tools.set_brightness(int(a.get("percent", 70))),
        ),
        ToolSpec(
            name="media_control",
            description="Control media playback (play_pause, next, prev, stop).",
            parameters={"action": "play_pause|next|prev|stop"},
            base_risk=RiskLevel.LOW,
            handler=lambda a, c: system_tools.media_control(str(a.get("action", "play_pause"))),
        ),
        ToolSpec(
            name="clipboard_read",
            description="Read text currently on the Windows clipboard.",
            parameters={},
            base_risk=RiskLevel.LOW,
            handler=lambda a, c: system_tools.clipboard_read(),
        ),
        ToolSpec(
            name="clipboard_write",
            description="Copy text to the Windows clipboard.",
            parameters={"text": "Text to copy"},
            base_risk=RiskLevel.MEDIUM,
            handler=lambda a, c: system_tools.clipboard_write(str(a.get("text", ""))),
        ),
        ToolSpec(
            name="create_reminder",
            description="Save a local reminder in SQLite that fires a Windows toast notification.",
            parameters={"title": "Reminder title", "when_text": "Natural time like 'in 15 minutes' or '8 PM' or ISO timestamp"},
            base_risk=RiskLevel.MEDIUM,
            handler=lambda a, c: _create_reminder_helper(a, c),
        ),
        ToolSpec(
            name="save_note",
            description="Save a short non-sensitive memory note in SQLite.",
            parameters={"text": "Short note text"},
            base_risk=RiskLevel.LOW,
            handler=lambda a, c: _save_note_helper(a, c),
        ),
        ToolSpec(
            name="get_telemetry",
            description="Read live Windows CPU, RAM, disk, GPU, and battery telemetry.",
            parameters={},
            base_risk=RiskLevel.LOW,
            handler=lambda a, c: json.dumps(automation.telemetry_snapshot(), ensure_ascii=False),
        ),
        ToolSpec(
            name="inspect_screen",
            description="Run local Windows OCR (plus optional vision model) on the primary screen.",
            parameters={"question": "Optional question about what is on screen"},
            base_risk=RiskLevel.HIGH,
            handler=lambda a, c: system_tools.inspect_screen_vision(
                str(a.get("question") or "Describe visible text and errors."),
                provider=str(c.get("llm_provider") or "ollama"),
                model=str(c.get("llm_model") or ""),
            ),
        ),
        ToolSpec(
            name="inspect_ui",
            description="Inspect interactive UI controls of the active or named Windows app.",
            parameters={"app": "Optional window title substring"},
            base_risk=RiskLevel.LOW,
            handler=lambda a, c: json.dumps(uia_tools.inspect_active_ui(a.get("app")), ensure_ascii=False),
        ),
        ToolSpec(
            name="click_ui",
            description="Click a button or menu item in the active or named Windows app.",
            parameters={"control": "Exact or partial control name", "app": "Optional window title"},
            base_risk=RiskLevel.MEDIUM,
            handler=lambda a, c: uia_tools.click_control(str(a.get("control", "")), a.get("app")),
        ),
        ToolSpec(
            name="navigate_menu",
            description="Navigate an application's menu path (e.g. ['File', 'New Tab']).",
            parameters={"path": "List of menu item names", "app": "Optional window title"},
            base_risk=RiskLevel.MEDIUM,
            handler=lambda a, c: uia_tools.navigate_menu(list(a.get("path") or []), a.get("app")),
        ),
        ToolSpec(
            name="window_action",
            description="Minimize, maximize, restore, snap_left, or snap_right a window.",
            parameters={"action": "minimize|maximize|restore|snap_left|snap_right", "app": "Optional window title"},
            base_risk=RiskLevel.LOW,
            handler=lambda a, c: uia_tools.window_action(str(a.get("action", "restore")), a.get("app")),
        ),
        ToolSpec(
            name="whatsapp_draft",
            description="Open WhatsApp with a prepared message draft for a contact. ALWAYS requires user approval.",
            parameters={"contact": "Recipient name", "message": "Exact message text"},
            base_risk=RiskLevel.HIGH,
            handler=lambda a, c: automation.handoff_whatsapp_message(str(a.get("contact", "")), str(a.get("message", ""))),
        ),
        ToolSpec(
            name="run_shell",
            description="Run a PowerShell command. Allowlisted read-only commands auto-run; arbitrary commands require approval.",
            parameters={"command": "PowerShell command"},
            base_risk=RiskLevel.HIGH,
            dynamic_risk=_shell_risk,
            handler=lambda a, c: system_tools.run_shell_command(str(a.get("command", ""))),
        ),
    ]
    return {t.name: t for t in tools}


def _organize_downloads_helper(ctx: dict[str, Any]) -> str:
    folder = automation.resolve_folder_path("downloads")
    moves = automation.propose_organize_folder(folder)
    if not moves:
        return "Downloads folder is already organized."
    undo = automation.apply_file_moves(moves)
    if ctx.get("on_undo_moves"):
        ctx["on_undo_moves"](undo)
    return f"Organized {len(undo)} file(s) inside Downloads."


def _create_reminder_helper(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    store = ctx.get("store")
    if not store:
        raise MitraProblem("Store unavailable.")
    title = str(args.get("title") or "Follow up")
    when_raw = str(args.get("when_text") or "in 1 hour")
    if len(when_raw) >= 16 and "T" in when_raw[:12]:
        due_str = when_raw[:16]
    else:
        due_str = automation.parse_due_datetime(when_raw).strftime("%Y-%m-%dT%H:%M")
    saved = store.save_reminder(title, due_str)
    return f"Reminder saved: '{saved['title']}' at {due_str.replace('T', ' ')}."


def _save_note_helper(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    store = ctx.get("store")
    if not store:
        raise MitraProblem("Store unavailable.")
    text = str(args.get("text") or "").strip()
    store.save_note(text)
    return f"Saved memory note: {text}"


def describe_tools_for_prompt(registry: dict[str, ToolSpec]) -> str:
    lines = []
    for t in registry.values():
        params = ", ".join(f"{k}: {v}" for k, v in t.parameters.items())
        lines.append(f"- {t.name}({params}) [risk={t.base_risk.label}]: {t.description}")
    return "\n".join(lines)


def tool_risk(spec: ToolSpec, args: dict[str, Any], ctx: dict[str, Any]) -> RiskLevel:
    return spec.dynamic_risk(args, ctx) if spec.dynamic_risk else spec.base_risk
