"""IntentEngine ported faithfully from core/IntentEngine.swift (English + Telugu + Tenglish)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .core import clean, matches, words
from .personality import PersonalityEngine

WAKE_PREFIX_RE = re.compile(
    r"^(?:(?:hey|hi|ok|okay|హే|హాయ్)[,\s]+)*(?:mith?raa?|మిత్రా?)(?:[,\s.!?:]+|$)+",
    re.IGNORECASE,
)
TELUGU_MIXED_RE = (
    r"\b(chey|cheyyi|cheyi|cheyyandi|chesi|cheddam|cheppu|chupinchu|chuddam|"
    r"naaku|naku|naa|repu|ivvala|ee|oka|ekkada|undi|undo|enti|kavali|penchu|"
    r"tagginchu|pettu|pampu|teesuko|teeskora|vellu|aapu|avunu|vaddhu|"
    r"chesthunnav|chestunnav|ardham|enduku|lo|ki|tho|gurinchi|taruvatha|tarvata)\b"
)

# Canonical app alias mapping shared with automation.py
APP_ALIASES: dict[str, str] = {
    "edge": "Microsoft Edge",
    "microsoft edge": "Microsoft Edge",
    "msedge": "Microsoft Edge",
    "chrome": "Google Chrome",
    "googlechrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "safari": "Google Chrome",  # Friendly fallback alias for users coming from macOS prompts
    "brave": "Brave Browser",
    "brave browser": "Brave Browser",
    "what s app": "WhatsApp",
    "whats app": "WhatsApp",
    "what app": "WhatsApp",
    "whatsapp": "WhatsApp",
    "వాట్సాప్": "WhatsApp",
    "సఫారి": "Google Chrome",
    "క్రోమ్": "Google Chrome",
    "visual studio code": "VS Code",
    "v s code": "VS Code",
    "vscode": "VS Code",
    "వి ఎస్ కోడ్": "VS Code",
    "settings": "Settings",
    "system settings": "Settings",
    "system preferences": "Settings",
    "terminal": "Windows Terminal",
    "windows terminal": "Windows Terminal",
    "wt": "Windows Terminal",
    "powershell": "PowerShell",
    "cmd": "Command Prompt",
    "command prompt": "Command Prompt",
    "explorer": "File Explorer",
    "file explorer": "File Explorer",
    "finder": "File Explorer",
    "notes": "Notepad",
    "notepad": "Notepad",
    "calc": "Calculator",
    "calculator": "Calculator",
    "paint": "Paint",
    "task manager": "Task Manager",
    "activity monitor": "Task Manager",
    "snipping tool": "Snipping Tool",
    "cursor": "Cursor",
    "pycharm": "PyCharm",
    "spotify": "Spotify",
    "discord": "Discord",
    "word": "Microsoft Word",
    "excel": "Microsoft Excel",
    "powerpoint": "PowerPoint",
    "outlook": "Outlook",
    "నోట్స్": "Notepad",
    "కాలిక్యులేటర్": "Calculator",
    "టెర్మినల్": "Windows Terminal",
    "ఫైండర్": "File Explorer",
}

KNOWN_APPS = [
    "Microsoft Edge",
    "Google Chrome",
    "Brave Browser",
    "WhatsApp",
    "VS Code",
    "File Explorer",
    "Windows Terminal",
    "PowerShell",
    "Command Prompt",
    "Cursor",
    "PyCharm",
    "Notepad",
    "Calculator",
    "Paint",
    "Photos",
    "Settings",
    "Task Manager",
    "Snipping Tool",
    "Spotify",
    "Discord",
    "Microsoft Word",
    "Microsoft Excel",
    "PowerPoint",
    "Outlook",
]


def canonical_app_name(text: str) -> str | None:
    key = words(text)
    if key in APP_ALIASES:
        return APP_ALIASES[key]
    for app in KNOWN_APPS:
        if words(app) == key:
            return app
    return None


def valid_app_name(text: str) -> bool:
    t = clean(text)
    if not t or len(t) > 80 or ".." in t:
        return False
    # Allow Unicode letters (incl. Telugu), digits, spaces, +._-
    for ch in t:
        cp = ord(ch)
        is_telugu = 0x0C00 <= cp <= 0x0C7F
        if not (ch.isalnum() or is_telugu or ch in " +._-"):
            return False
    return True


def first_captures(pattern: str, text: str, flags: int = 0) -> list[str] | None:
    m = re.search(pattern, text, flags)
    if not m:
        return None
    return [g if g is not None else "" for g in m.groups()]


@dataclass
class Intent:
    kind: str
    data: dict[str, Any]


def normalize_input(raw: str, store: Any = None) -> dict[str, Any]:
    trimmed = clean(raw)
    has_telugu_script = bool(re.search(r"[\u0C00-\u0C7F]", trimmed))
    body = trimmed
    while True:
        nxt = clean(WAKE_PREFIX_RE.sub("", body))
        if nxt == body:
            break
        body = nxt
    alias_expanded = False
    if store is not None and body:
        alias = store.resolve_alias(body)
        if alias:
            body = alias["command"]
            alias_expanded = True
    w = words(body)
    has_mixed = has_telugu_script or matches(words(trimmed), TELUGU_MIXED_RE) or matches(w, TELUGU_MIXED_RE)
    return {
        "original": trimmed,
        "strippedWake": body,
        "normalizedWords": w,
        "hasTeluguMixedMarkers": has_mixed,
        "hasTeluguScript": has_telugu_script,
        "aliasExpanded": alias_expanded,
    }


def _clean_contact(raw: str) -> str:
    s = re.sub(r"^(?:to|for|with|open)\s+", "", raw, flags=re.IGNORECASE)
    return s.strip(" \t\r\n.,!?;:'\"“”‘’")


def _clean_message(raw: str) -> str:
    return raw.strip().strip("\"'“”‘’").strip(".").strip()


def _match_prohibited(raw: str, q: str) -> str | None:
    if re.search(r"[;|&$`<>]\s*\S", raw) or matches(q, r"\b(sudo|rm -rf|rm rf|mkfs|dd if|format c|del /s|rd /s)\b"):
        return "Shell command chaining and privileged or destructive commands are disabled for safety."
    if re.match(r"^(?:open|launch|run)\s+(?:/|~|\.\.|[A-Za-z]:\\)", raw, re.IGNORECASE):
        return "Opening arbitrary filesystem paths as applications is disabled."
    if matches(q, r"\b(delete|erase|remove|wipe|destroy|uninstall)\b") and not matches(
        q, r"\b(memory|memories|note|conversation|chat|history|alias|project alias|reminder)\b"
    ):
        return "Bulk file or folder deletion is disabled for safety."
    if matches(q, r"\b(disable security|turn off firewall|disable defender|disable uac|bypass|purchase|buy|publish)\b"):
        return "Modifying system security protections or making purchases/publications is disabled."
    if matches(q, r"\binstall\b") and not matches(q, r"\b(explain|what is|how to install)\b"):
        return "Unverified package installation is disabled."
    return None


def _split_compound(text: str) -> list[str] | None:
    lower = text.lower()
    if any(k in lower for k in ("remind", "remember", "is inside", "whatsapp", "message")):
        return None
    replaced = re.sub(r"\s+(?:and then|then|and|taruvatha|tarvata)\s+|,\s*then\s+", "\x1f", text, flags=re.IGNORECASE)
    if "\x1f" in replaced:
        parts = [clean(p) for p in replaced.split("\x1f") if clean(p)]
        return parts if len(parts) >= 2 else None
    m = re.search(r"\s+chesi\s+", lower)
    if m:
        left = clean(text[: m.start()]) + " chey"
        right = clean(text[m.end() :])
        if left and right:
            return [left, right]
    return None


def _parse_whatsapp_workflow(raw_text: str, q: str) -> Intent | None:
    text = raw_text.strip(".!? \n\t")
    # Pattern 1: "Open WhatsApp and open Sundari chat and send hi"
    m = first_captures(
        r"^(?:open\s+whatsapp(?:\s*(?:,|and|then)\s*|\s+))?(?:open\s+)?([A-Za-z0-9_ .-]{1,40}?)\s+chat"
        r"(?:\s*(?:,|and|then)\s*|\s+)(?:send|message|say)\s+(.+)$",
        text,
        re.IGNORECASE,
    )
    if m:
        contact, msg = _clean_contact(m[0]), _clean_message(m[1])
        if contact and msg:
            return Intent("whatsAppWorkflow", {"contact": contact, "message": msg})

    # Pattern 2: "Open WhatsApp and open Sundari chat"
    m = first_captures(
        r"^(?:open\s+whatsapp(?:\s*(?:,|and|then)\s*|\s+)|whatsapp\s+lo\s+)(?:open\s+)?"
        r"([A-Za-z0-9_ .-]{1,40}?)\s+chat(?:\s+open\s+chey(?:yi)?)?$",
        text,
        re.IGNORECASE,
    )
    if m:
        contact = _clean_contact(m[0])
        if contact:
            return Intent("whatsAppWorkflow", {"contact": contact, "message": None})

    # Pattern 3: Telugu-English "Sundari ki hi message pettu"
    m = first_captures(
        r"^(?:whatsapp\s+lo\s+)?([A-Za-z0-9_ .-]{1,35}?)\s+ki\s+(.+?)\s+"
        r"(?:ani\s+)?(?:message\s+(?:pettu|pampu|send\s+chey(?:yi)?)|pettu|pampu|send\s+chey(?:yi)?)$",
        text,
        re.IGNORECASE,
    )
    if m:
        contact, msg = _clean_contact(m[0]), _clean_message(m[1])
        if contact and msg:
            return Intent("whatsAppWorkflow", {"contact": contact, "message": msg})

    # Pattern 4: "Send hi to Sundari on WhatsApp"
    m = first_captures(
        r"^(?:open\s+whatsapp(?:\s*(?:,|and|then)\s*)|\s*)send\s+(?:a\s+message\s+)?['\"]?(.+?)['\"]?"
        r"\s+to\s+([A-Za-z0-9_ .-]{1,35}?)(?:\s+(?:on|in)\s+whatsapp)?$",
        text,
        re.IGNORECASE,
    )
    if m:
        msg, contact = _clean_message(m[0]), _clean_contact(m[1])
        if contact and msg and msg.lower() not in ("a message", "message"):
            return Intent("whatsAppWorkflow", {"contact": contact, "message": msg})

    # Pattern 5: "Send message to Sundari saying hi"
    m = first_captures(
        r"^(?:open\s+whatsapp(?:\s*(?:,|and|then)\s*|\s+))?(?:send\s+(?:a\s+)?message\s+to|message)\s+"
        r"([A-Za-z0-9_ .-]{1,35}?)(?:\s+saying|\s*:\s*|\s+that)\s+(.+?)(?:\s+on\s+whatsapp)?$",
        text,
        re.IGNORECASE,
    )
    if m:
        contact, msg = _clean_contact(m[0]), _clean_message(m[1])
        if contact and msg:
            return Intent("whatsAppWorkflow", {"contact": contact, "message": msg})

    if "whatsapp" in q and matches(q, r"\b(send|message|pettu|pampu|chat)\b"):
        return Intent("clarifyWhatsApp", {})
    return None


def _parse_reminder(text: str) -> Intent:
    title = ""
    m = first_captures(r"remind\s+me\s+(?:to\s+)?(.+?)(?:\s+(?:at|on|in|tomorrow|repu)\b.*)?$", text, re.IGNORECASE)
    if m:
        title = clean(m[0])
    else:
        m = first_captures(
            r"(?:repu|tomorrow|today)\s+(?:\d{1,2}(?::\d{2})?\s*(?:am|pm)?\s+)?(?:ki\s+)?(.+?)\s+(?:ani\s+)?reminder\s+(?:set\s+chey|pettu)",
            text,
            re.IGNORECASE,
        )
        if m:
            title = clean(m[0])
        else:
            m = first_captures(r"^(.+?)\s+reminder\s+(?:set\s+chey|pettu)$", text, re.IGNORECASE)
            if m:
                candidate = re.sub(
                    r"\b(?:repu|tomorrow|today|at|on|\d{1,2}(?::\d{2})?\s*(?:am|pm)?|ki)\b",
                    "",
                    m[0],
                    flags=re.IGNORECASE,
                )
                title = clean(candidate)
    title = re.sub(r"^(?:create|set)\s+(?:a\s+)?reminder(?:\s+(?:to|for))?\s*", "", title, flags=re.IGNORECASE).strip()
    return Intent("reminder", {"title": title, "whenText": text})


def _parse_create_document(text: str, q: str) -> Intent | None:
    if not (matches(q, r"\b(create|new|make)\b") and matches(q, r"\b(file|document|doc|note|markdown|text)\b")):
        return None
    folder_hint = "project" if "project" in text.lower() else "documents"
    m = first_captures(r"(?:called|named)\s+['\"]?([A-Za-z0-9_ .-]+)['\"]?", text, re.IGNORECASE)
    if m:
        return Intent("createDocument", {"name": clean(m[0]), "content": None, "folderHint": folder_hint})
    m = first_captures(r"([A-Za-z0-9_-]+\.(?:txt|md|swift|py|js|json|html|ts))", text, re.IGNORECASE)
    if m:
        return Intent("createDocument", {"name": m[0], "content": None, "folderHint": folder_hint})
    return Intent("createDocument", {"name": None, "content": None, "folderHint": folder_hint})


def _parse_search_files(text: str, q: str) -> Intent | None:
    if matches(q, r"\bekkada\s+undi\b"):
        target = re.sub(r"\b(?:ee|file|ekkada|undi)\b", "", text, flags=re.IGNORECASE).strip(" \t\r\n.,!?;:'\"")
        return Intent("searchFiles", {"query": target, "folderHint": None})
    m = first_captures(
        r"(?:find|search(?:\s+for)?|locate|where\s+is)\s+(?:the\s+)?(?:file\s+)?['\"]?"
        r"([A-Za-z0-9_.*? -]+?)['\"]?(?:\s+(?:in|inside)\s+(downloads|documents|desktop|project))?$",
        text,
        re.IGNORECASE,
    )
    if m:
        query = clean(m[0])
        folder = m[1].lower() if len(m) > 1 and m[1] else None
        if query and query.lower() not in ("file", "files"):
            return Intent("searchFiles", {"query": query, "folderHint": folder})
    m = first_captures(
        r"(downloads|documents|desktop|project)\s+lo\s+([A-Za-z0-9_.* -]+?)\s+(?:files?\s+)?(?:vethuku|chupinchu|find|search)",
        text,
        re.IGNORECASE,
    )
    if m:
        return Intent("searchFiles", {"query": clean(m[1]), "folderHint": m[0].lower()})
    return None


def _parse_close_app(q: str) -> Intent | None:
    if q in ("close it", "quit it", "close that", "close app", "daanni close chey"):
        return Intent("closeApp", {"name": None})
    if matches(q, r"\b(close|quit|exit)\b|మూసివేయి"):
        candidate = clean(
            re.sub(
                r"^(please )?(close|quit|exit) (the )?| (close|quit)( chey| cheyyi| cheyi| cheyyandi)?$",
                "",
                q,
            )
        )
        if candidate and candidate != q and not matches(candidate, r"\b(window|tab|mitra)\b"):
            return Intent("closeApp", {"name": canonical_app_name(candidate) or candidate})
    return None


def _parse_switch_window(text: str, q: str) -> Intent | None:
    if q in ("switch window", "next window", "switch windows", "change window", "window marchu"):
        return Intent("switchWindow", {"name": None})
    m = first_captures(
        r"^(?:switch|go|bring)\s+(?:to\s+)?([A-Za-z0-9 ]+?)(?:\s+window|\s+to\s+front)?$",
        text,
        re.IGNORECASE,
    )
    if m:
        candidate = clean(m[0])
        if candidate and not matches(words(candidate), r"\b(teacher|friend|mentor|professional|jarvis|care|english|telugu|mode)\b"):
            return Intent("switchWindow", {"name": canonical_app_name(candidate) or candidate})
    return None


def _parse_open_app(text: str, q: str) -> Intent | None:
    if matches(q, r"\b(open|launch|start)\b|ఓపెన్"):
        if re.search(r"[/\\:;|&$<>~\n\r]", text):
            return None
        cleaned = re.sub(r"^please | please$", "", q)
        name = clean(
            re.sub(
                r"^(open|launch|start) (the )?| (open|ఓపెన్)( chey| cheyyi| cheyi| cheyyandi| చేయి| చెయ్| చెయ్యి)?$",
                "",
                cleaned,
            )
        )
        if name and name != cleaned and valid_app_name(name) and not matches(
            name,
            r"\b(and|then|chesi|project|folder|file|run|open|change|execute|command|script|document|note|menu|chat)\b",
        ):
            return Intent("openApp", {"name": canonical_app_name(name) or name})
    return None


def _parse_teach(text: str, q: str, active_topic: str | None) -> Intent | None:
    next_requests = {
        "next", "next step", "continue", "continue please", "please continue", "go on",
        "taruvatha", "tarvata", "next lesson", "next concept", "continue the lesson",
        "next topic", "కొనసాగించు", "తర్వాత",
    }
    if q in next_requests and active_topic:
        return Intent("teach", {"topic": active_topic, "action": "next"})
    if q in ("example", "give example", "show example", "oka example ivvu") and active_topic:
        return Intent("teach", {"topic": active_topic, "action": "example"})
    if matches(q, r"^(quiz|quiz me|ask me a question|test me)$") and active_topic:
        return Intent("teach", {"topic": active_topic, "action": "quiz"})

    topic_pat = r"(java loops|java|python|swift|arrays|git)"
    req_pat = (
        r"^(?:(?:hey|hi) )?(?:(?:please|can you|could you|would you) )?"
        r"(?:explain|explain to me|teach me|tell me about|what is|what s|help me learn|i want to learn|give me an example of) (?:about )?"
    )
    m = first_captures(req_pat + topic_pat + r"(?: programming| basics| please| in telugu| in english| to me)?$", q)
    if m:
        return Intent("teach", {"topic": m[0], "action": "explain"})
    m = first_captures(
        r"^(?:(?:naku|naaku|నాకు) )?" + topic_pat + r" (?:explain|teach|gurinchi|ante)(?: (?:chey|cheyyi|cheyi|cheppu|cheppandi|cheyandi|c|chi|jay|enti|చెప్పు|చేయి))?$",
        q,
    )
    if m:
        return Intent("teach", {"topic": m[0], "action": "explain"})
    if matches(q, r"^(నాకు )?జావా (గురించి చెప్పు|ఎక్స్ప్లెయిన్ చేయి|అంటే ఏంటి)$"):
        return Intent("teach", {"topic": "java", "action": "explain"})
    m = first_captures(r"^(?:quiz me on|ask me.*about)\s+(.+)$", text, re.IGNORECASE)
    if m:
        return Intent("teach", {"topic": words(m[0]), "action": "quiz"})
    m = first_captures(r"^(?:naaku|naku)\s+(.+?)\s+(?:explain|teach)\s+(?:chey|cheyyi|cheyi|cheppu)$", text, re.IGNORECASE)
    if m:
        return Intent("teach", {"topic": words(m[0]), "action": "explain"})
    m = first_captures(r"^(.+?)\s+(?:explain|teach)\s+(?:chey|cheyyi|cheyi|cheppu)$", text, re.IGNORECASE)
    if m:
        return Intent("teach", {"topic": words(m[0]), "action": "explain"})
    m = first_captures(r"^(?:explain|teach me|teach|learn)\s+(?:about\s+)?(.+?)(?:\s+with\s+.*)?$", text, re.IGNORECASE)
    if m:
        topic = words(m[0])
        if not matches(topic, r"\b(selected file|this code|my code|screen)\b"):
            return Intent("teach", {"topic": topic, "action": "explain"})
    return None


def parse_single(raw_text: str, store: Any = None, active_topic: str | None = None) -> Intent:
    text = raw_text.strip(".!? \n\t")
    q = words(text)

    if q in (
        "open youtube", "youtube open chey", "youtube open cheyyi",
        "open youtube in safari", "open youtube in chrome", "open youtube in edge",
        "open you tube", "you tube open chey",
    ):
        return Intent("openYouTube", {})

    if q in ("hi", "hello", "hey", "namaste", "good morning", "good evening", "good afternoon"):
        return Intent("wakeGreeting", {})
    if matches(q, r"^(em chesthunnav|em chestunnav|how are you|ela unnav|whats up|what s up|bagunnava)$"):
        return Intent("howAreYou", {})
    if matches(q, r"^(help|what can you do|commands|em cheyyagalavu|capabilities)$"):
        return Intent("help", {})
    if matches(q, r"^(system status|check permissions|permissions|diagnostics|mic status|voice status)$"):
        return Intent("diagnostics", {})

    if q in ("delete my conversation history", "clear conversation", "clear chat", "new chat", "reset chat"):
        return Intent("clearConversation", {})
    if "what do you remember" in q or q.startswith("forget ") or "export my memor" in q or matches(q, r"^(show|open|view) memor(y|ies)$"):
        return Intent("openMemories", {})

    # Save project path
    m = first_captures(r"(?:my\s+)?(.+?)\s+project\s+(?:is\s+)?(?:inside|in|at|path\s+is)\s+(.+)$", text, re.IGNORECASE)
    if m:
        prefix = clean(re.sub(r"^remember\s+(?:that\s+)?", "", words(m[0]), flags=re.IGNORECASE))
        alias = (prefix if prefix else "main") + " project"
        return Intent("saveProject", {"alias": alias, "path": clean(m[1]).strip(".")})
    m = first_captures(r"^(?:my\s+)?project\s+(?:is\s+)?(?:inside|in|at|path\s+is)\s+(.+)$", text, re.IGNORECASE)
    if m:
        return Intent("saveProject", {"alias": "main project", "path": clean(m[0]).strip(".")})
    m = first_captures(r"^na\s+(.+?\s+)?project\s+(.+?)\s+lo\s+undi$", text, re.IGNORECASE)
    if m:
        prefix = words(m[0])
        alias = (prefix if prefix else "main") + " project"
        return Intent("saveProject", {"alias": alias, "path": clean(m[1]).strip(".")})

    # Save custom command alias
    m = first_captures(r"^(?:when i say|alias|shortcut)\s+['\"]?(.+?)['\"]?\s+(?:means|open|run|do|->|=)\s+(.+)$", text, re.IGNORECASE)
    if m:
        rhs = clean(m[1]).strip(".")
        if " open " in text.lower() and not rhs.lower().startswith("open "):
            rhs = "open " + rhs
        return Intent("saveAlias", {"phrase": clean(m[0]), "command": rhs})

    # Save memory note
    if matches(q, r"^(remember |remember this)"):
        val = re.sub(r"^remember(?: this| that)?[: ,]*", "", text, flags=re.IGNORECASE).strip(". ")
        return Intent("saveMemory", {"text": val})

    # Language & personality
    if "only english" in q or matches(q, r"^(speak|reply|talk) (only )?(in )?english$"):
        return Intent("setLanguage", {"language": "English"})
    if matches(q, r"^(speak|reply|talk) (in )?(telugu english|telugu and english|mixed|tenglish)$") or q == "telugu lo matladu":
        return Intent("setLanguage", {"language": "Telugu + English"})
    if matches(q, r"^(speak|reply|talk) (in )?telugu script$"):
        return Intent("setLanguage", {"language": "Telugu"})
    for mode in PersonalityEngine.MODES:
        ml = mode.lower()
        if matches(q, rf"^(switch to |set |use )?{ml}( mode| personality| style)?$") or q == f"be my {ml}":
            return Intent("setPersonality", {"mode": mode})

    # Volume
    if matches(q, r"\bvolume\b") or matches(q, r"^(mute|unmute)( audio| sound| volume)?$"):
        if matches(q, r"\b(unmute|sound on)\b"):
            return Intent("volume", {"action": "unmute"})
        if matches(q, r"\b(mute|silent|aapu|off)\b"):
            return Intent("volume", {"action": "mute"})
        if matches(q, r"\b(up|increase|raise|higher|penchu|ekkuva|loud|louder)\b"):
            return Intent("volume", {"action": "up"})
        if matches(q, r"\b(down|decrease|lower|reduce|tagginchu|takkuva|quieter|soft)\b"):
            return Intent("volume", {"action": "down"})
        m = first_captures(r"(\d{1,3})\s*%?", text)
        if m and int(m[0]) <= 100:
            return Intent("volume", {"action": "set", "level": int(m[0]) / 100.0})

    # Undo moves / edits
    if q in ("undo code edit", "restore code"):
        return Intent("undoCodeEdit", {})
    if matches(q, r"^(undo|undo moves|undo file moves)$"):
        return Intent("undoMoves", {})

    # Organize Downloads
    if matches(q, r"downloads?") and matches(q, r"\b(arrange|organize|sort)\b"):
        return Intent("organizeFolder", {"folder": "downloads"})

    # Reminders
    if matches(q, r"\b(remind|reminder)\b|గుర్తు"):
        return _parse_reminder(text)

    # Screenshot / Screen OCR
    if matches(q, r"\bscreenshot\b") and matches(q, r"\b(take|save|capture|teesuko|teeskora|chey)\b"):
        return Intent("takeScreenshot", {})
    if (matches(q, r"\bscreen\b|స్క్రీన్") and matches(q, r"\b(visible|error|read|explain|see|what|undi|show|chupinchu)\b|చూపి")) or q in ("show the error", "show error"):
        return Intent("readScreen", {})

    doc = _parse_create_document(text, q)
    if doc:
        return doc

    srch = _parse_search_files(text, q)
    if srch:
        return srch

    # Read / inspect / fix file
    if matches(q, r"^(ee code lo error enti|explain (this |my |selected )?(code|file)|review (my |this |selected )?(code|file)|fix (it|this code|my code|selected file)|propose fix)$"):
        return Intent("readFile", {"target": None})
    m = first_captures(r"^(?:read|open|show|inspect)\s+(?:file\s+)?([A-Za-z0-9_./\\-]+\.[A-Za-z0-9]{1,8})$", text, re.IGNORECASE)
    if m:
        return Intent("readFile", {"target": m[0]})

    # Run project check
    if matches(q, r"^(run it|run chey|run cheyyi|check chey|test chey|run tests|check it|test it|run project check|project run chey|na project run chey|run my project|project check chey|git status)$"):
        return Intent("runProjectCommand", {"command": "git status" if q == "git status" else None})

    # Open project / saved project alias
    if matches(q, r"^(open (my |the |my latest )?project( folder)?|na project( folder)? open chey|project( folder)? chupinchu)$"):
        return Intent("openFolder", {"target": "project"})
    m = first_captures(r"^open\s+(?:my\s+|the\s+)?(.+?)\s+project(?:\s+folder)?$", text, re.IGNORECASE)
    if m and words(m[0]) not in ("my", "the", "my latest", "na"):
        return Intent("openFolder", {"target": words(m[0]) + " project"})

    # Standard folders
    for folder in ("downloads", "documents", "desktop", "applications", "home"):
        if matches(q, rf"^(open|show) (my )?{folder}( folder)?$") or matches(
            q, rf"^{folder}( folder)? (open|show|chupinchu)( chey| cheyyi| cheyi)?$"
        ):
            return Intent("openFolder", {"target": folder})
    if matches(q, r"^(డౌన్లోడ్స్)( ఫోల్డర్)? (ఓపెన్)( చేయి| చెయ్| చెయ్యి)?$"):
        return Intent("openFolder", {"target": "downloads"})

    cl = _parse_close_app(q)
    if cl:
        return cl

    sw = _parse_switch_window(text, q)
    if sw:
        return sw

    op = _parse_open_app(text, q)
    if op:
        return op

    tc = _parse_teach(text, q, active_topic)
    if tc:
        return tc

    return Intent("unsupported", {"query": raw_text})


def parse_intents(
    raw: str,
    store: Any = None,
    awaiting_confirmation: bool = False,
    active_topic: str | None = None,
) -> tuple[dict[str, Any], list[Intent]]:
    norm = normalize_input(raw, store=store)
    q = norm["normalizedWords"]
    text = norm["strippedWake"]

    if not text and norm["original"]:
        return norm, [Intent("wakeGreeting", {})]
    if not q:
        return norm, [Intent("unsupported", {"query": raw})]

    if q in ("stop", "stop mitra", "cancel", "cancel mitra", "stop it", "cancel it", "aapu", "mitra aapu", "cancel chey", "stop chey"):
        return norm, [Intent("stop", {})]

    if awaiting_confirmation:
        if q in ("yes", "yeah", "yep", "sure", "ok", "okay", "send", "send it", "approve", "go ahead", "do it", "avunu", "chey", "pampu", "pettu", "send chey"):
            return norm, [Intent("affirm", {})]
        if q in ("no", "nope", "cancel", "dont", "don t", "stop", "vaddhu", "vaddu", "oddu", "reject", "decline"):
            return norm, [Intent("deny", {})]

    if matches(q, r"^(don t|dont|do not|never|vaddu|vaddhu) "):
        return norm, [Intent("negatedInstruction", {})]

    blocked = _match_prohibited(text, q)
    if blocked:
        return norm, [Intent("prohibited", {"reason": blocked})]

    wa = _parse_whatsapp_workflow(text, q)
    if wa:
        return norm, [wa]

    compound = _split_compound(text)
    if compound:
        parsed_list: list[Intent] = []
        for clause in compound:
            p = parse_single(clause, store=store, active_topic=active_topic)
            if p.kind == "prohibited":
                return norm, [p]
            parsed_list.append(p)
        if len(parsed_list) >= 2 and not any(p.kind == "unsupported" for p in parsed_list):
            return norm, parsed_list

    return norm, [parse_single(text, store=store, active_topic=active_topic)]
