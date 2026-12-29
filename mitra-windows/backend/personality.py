"""PersonalityEngine ported faithfully from core/PersonalityEngine.swift (adapted for Windows)."""
from __future__ import annotations

from typing import Any


class PersonalityEngine:
    MODES = ["Automatic", "Friend", "Teacher", "Mentor", "Care", "Professional", "Jarvis"]
    LANGUAGES = ["Match me", "English", "Telugu + English", "Telugu"]

    def __init__(self) -> None:
        self._recent: dict[str, int] = {}

    def spoken_summary(self, text: str, failed: bool, language: str) -> str:
        if failed and (len(text) > 95 or "/" in text or "\\" in text or "\n" in text):
            if language == "Telugu + English":
                return "Complete avvaledu. Details screen meeda unnayi."
            return "I couldn't finish that. Details are on screen."
        short = text.split("```", 1)[0].strip()
        if len(short) <= 245:
            return short
        prefix = short[:220]
        cut = max(prefix.rfind("."), prefix.rfind("!"), prefix.rfind("?"))
        if cut < 40:
            cut = prefix.rfind(" ")
        if cut < 1:
            cut = len(prefix)
        return prefix[:cut].rstrip() + ". More on screen."

    def resolved_language(self, configured: str, norm: dict[str, Any]) -> str:
        if configured == "Match me":
            if norm.get("hasTeluguScript"):
                return "Telugu"
            if norm.get("hasTeluguMixedMarkers"):
                return "Telugu + English"
            return "English"
        return configured

    def _pick(self, key: str, options: list[str]) -> str:
        if not options:
            return ""
        nxt = (self._recent.get(key, -1) + 1) % len(options)
        self._recent[key] = nxt
        return options[nxt]

    def wake_greeting(self, mode: str, language: str) -> str:
        if language == "Telugu":
            return self._pick("wake_te", ["చెప్పు, ఏం కావాలి?", "నేను వింటున్నాను, చెప్పు.", "హే! ఏం సహాయం చేయాలి?"])
        if language == "Telugu + English":
            if mode in ("Professional", "Jarvis"):
                return self._pick("wake_te_pro", ["Yes, cheppandi — what should I do?", "Ready. Em task cheyyali?"])
            return self._pick("wake_te_en", ["Cheppu, em kavali?", "Haan cheppu, ready unna!", "Hey! Em help cheyyali?"])
        if mode in ("Professional", "Jarvis"):
            return self._pick("wake_en_pro", ["Yes, how can I assist?", "Listening. What would you like me to run?", "Ready for your command."])
        return self._pick("wake_en", ["Hey! What do you need?", "I'm listening, go ahead.", "Yes, tell me!"])

    def status_reply(self, mode: str, language: str) -> str:
        if language in ("Telugu + English", "Telugu"):
            return self._pick("status_te", [
                "Ikkaade unna, ready ga unna. Apps open cheyadam, files search cheyadam, reminders, leda Java/Python basics cheppadam — em cheddam?",
                "Mitra Core local ga run avuthundi. Nuvvu cheppina task cheyadaniki ready unna!",
            ])
        return self._pick("status_en", [
            "Running locally on Windows with Mitra Core. Ready to open apps, manage files or projects, set reminders, or study together.",
            "All systems local and ready. What task should we take up?",
        ])

    def app_opening(self, app: str, mode: str, language: str, completed: bool) -> str:
        if language in ("Telugu + English", "Telugu"):
            if completed:
                return self._pick(f"app_open_te_{app}", [
                    f"Sure, {app} open chesanu.",
                    f"{app} open ayindi.",
                    f"Done! {app} mundu pettanu.",
                ])
            return f"Sure, {app} open chesthunna."
        if mode in ("Professional", "Jarvis"):
            return self._pick(f"app_pro_{app}", [f"{app} is open and focused.", f"Switched to {app}."])
        return self._pick(f"app_en_{app}", [f"Sure, {app} is open.", f"Opened {app} for you.", f"Here is {app}."])

    def folder_opened(self, label: str, language: str) -> str:
        if language in ("Telugu + English", "Telugu"):
            return self._pick("folder_te", [f"Sure, {label} Explorer lo open chesanu.", f"{label} chupisthunna."])
        return self._pick("folder_en", [f"Opened {label} in File Explorer.", f"Showing {label} in File Explorer."])

    def whatsapp_prompt(self, contact: str, message: str, language: str) -> str:
        if language in ("Telugu + English", "Telugu"):
            return f"{contact} ki '{message}' send cheyyala?"
        return f"Send '{message}' to {contact} on WhatsApp?"

    def whatsapp_sent(self, contact: str, language: str) -> str:
        if language in ("Telugu + English", "Telugu"):
            return self._pick("wa_sent_te", ["Message prepare chesanu — WhatsApp lo check chesi Send cheyyandi.", f"Done! {contact} chat WhatsApp lo open ayindi."])
        return self._pick("wa_sent_en", [f"WhatsApp opened with draft for {contact}.", f"Verified — {contact} message ready in WhatsApp."])

    def tutor_start(self, topic: str, language: str) -> str:
        if language in ("Telugu + English", "Telugu"):
            return self._pick("tutor_te", [
                "Okay, basic concepts nunchi start cheddam.",
                f"Sure! {topic} simple ga step by step chuddam.",
            ])
        return self._pick("tutor_en", [
            "Okay, let's start from the basic concepts.",
            f"Sure, let's walk through {topic} step by step.",
        ])

    def unsupported_reply(self, query: str, mode: str, language: str) -> str:
        if language in ("Telugu + English", "Telugu"):
            return self._pick("unsup_te", [
                "Ee request Mitra Core deterministic grammar lo ledu. Nenu general-purpose LLM lekunda local ga run avuthanu (Settings lo optional local Ollama enable cheyyochu). Apps open/close cheyadam, WhatsApp draft flow, folders/files search, reminders, screen OCR, volume control, leda Java/Python/Swift lessons adagochu.",
                "Sorry, adi na supported local commands bayata undi. Supported Windows desktop tasks leda built-in coding lessons adugu — leda Settings lo optional Ollama mode on chey!",
            ])
        return self._pick("unsup_en", [
            "That request is outside Mitra Core's deterministic capabilities. Mitra runs locally without a general-purpose LLM by default (you can optionally enable local Ollama in Settings). I can open/close apps, automate supported workflows, search/create/organize files, run project checks, set reminders, read screen text, adjust volume, or teach built-in coding lessons (Java, Python, Swift, Git).",
            "I don't guess open-ended answers in deterministic mode. Ask me to control Windows apps, manage local projects and files, set reminders, read your screen, or teach a supported coding topic — or enable optional local Ollama in Settings.",
        ])

    def capabilities_summary(self, language: str) -> str:
        if language in ("Telugu + English", "Telugu"):
            return (
                "Mitra Core local ga work chesthundi (Windows edition, no cloud keys):\n"
                "• Apps & Windows: \"Chrome open chey\", \"WhatsApp open chey\", \"VS Code close chey\", \"Switch to Notepad\"\n"
                "• Multi-step WhatsApp: \"Open WhatsApp and open Sundari chat and send hi\" (preview & confirmation tho)\n"
                "• Files & Projects: \"My main project is inside Documents/Projects\", \"Open my main project\", \"Run it\", \"Downloads folder chupinchu\", \"Ee file ekkada undi?\", \"Create a file notes.md\"\n"
                "• System & Reminders: \"Volume penchu\", \"Repu 8 PM ki reminder set chey\", \"What is visible on my screen?\", \"Screenshot teesuko\"\n"
                "• Study & Memory: \"Naaku Java explain chey\", \"Remember I prefer dark mode\", \"What do you remember?\""
            )
        return (
            "MITRA CORE — Local Task Intelligence for Windows (no cloud APIs required):\n"
            "• Apps & Windows: Open/close/switch apps, focus windows, open YouTube\n"
            "• WhatsApp Workflow: Open WhatsApp Desktop/Web, preview recipient & message, confirm before handing off\n"
            "• Projects & Files: Save project paths in SQLite, search files, create docs, organize Downloads, run checks (Python/Node/npm/git)\n"
            "• System & Reminders: Natural English/Telugu reminders with local notifications, Windows volume control, WinRT Screen OCR, screenshots\n"
            "• Learning & Memory: Interactive offline lessons (Java, Python, Swift, Git, Arrays) & editable SQLite memory"
        )
