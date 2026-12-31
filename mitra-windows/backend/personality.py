"""MITRA 7 Personality Engine (calm, sharp, respectful English + Telugu/Tenglish)."""
from __future__ import annotations

from typing import Any


class PersonalityEngine:
    MODES = ["Automatic", "Friend", "Teacher", "Mentor", "Care", "Professional", "Jarvis"]
    LANGUAGES = ["Match me", "English", "Telugu + English", "Telugu"]
    TONES = ["Balanced", "Formal", "Casual"]
    LENGTHS = ["Concise", "Detailed"]

    def __init__(self) -> None:
        self._recent: dict[str, int] = {}
        self.user_name: str = ""
        self.tone: str = "Balanced"
        self.response_length: str = "Concise"
        self.greeting_enabled: bool = True

    def configure(
        self,
        user_name: str = "",
        tone: str = "Balanced",
        response_length: str = "Concise",
        greeting_enabled: bool = True,
    ) -> None:
        self.user_name = (user_name or "").strip()[:40]
        if tone in self.TONES:
            self.tone = tone
        if response_length in self.LENGTHS:
            self.response_length = response_length
        self.greeting_enabled = bool(greeting_enabled)

    def _name_suffix(self) -> str:
        return f" {self.user_name}" if self.user_name and self.greeting_enabled else ""

    def spoken_summary(self, text: str, failed: bool, language: str) -> str:
        if failed and (len(text) > 95 or "/" in text or "\\" in text or "\n" in text):
            if language == "Telugu":
                return "పూర్తి చేయలేకపోయాను. వివరాలు స్క్రీన్ మీద ఉన్నాయి."
            if language == "Telugu + English":
                return "Complete avvaledu. Details screen meeda unnayi."
            return "I couldn't finish that. Details are on screen."
        short = text.split("```", 1)[0].strip()
        limit = 340 if self.response_length == "Detailed" else 245
        if len(short) <= limit:
            return short
        prefix = short[: limit - 25]
        cut = max(prefix.rfind("."), prefix.rfind("!"), prefix.rfind("?"), prefix.rfind("।"))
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
            if self.tone == "Formal" or mode in ("Professional", "Jarvis"):
                return self._pick("wake_te_f", ["చెప్పండి, ఏ సహాయం చేయాలి?", "నేను సిద్ధంగా ఉన్నాను, చెప్పండి."])
            return self._pick("wake_te", ["చెప్పు, ఏం కావాలి?", "నేను వింటున్నాను, చెప్పు.", "హే! ఏం సహాయం చేయాలి?"])
        if language == "Telugu + English":
            if self.tone == "Formal" or mode in ("Professional", "Jarvis"):
                return self._pick("wake_te_pro", ["Yes, cheppandi — what should I do?", "Ready. Em task cheyyali?"])
            return self._pick("wake_te_en", ["Cheppu, em kavali?", "Haan cheppu, ready unna!", "Hey! Em help cheyyali?"])
        if self.tone == "Formal" or mode in ("Professional", "Jarvis"):
            return self._pick("wake_en_pro", [f"Yes{self._name_suffix()}, how can I assist?", "Listening. What would you like me to run?", "Ready for your command."])
        return self._pick("wake_en", [f"Hey{self._name_suffix()}! What do you need?", "I'm listening, go ahead.", "Yes, tell me!"])

    def status_reply(self, mode: str, language: str) -> str:
        if language == "Telugu":
            return self._pick("status_te_s", [
                "మీ సిస్టమ్ ప్రస్తుతం బాగానే పనిచేస్తోంది. కావాలంటే CPU మరియు RAM usage వివరంగా చెప్తాను.",
                "MITRA 7 local గా సిద్ధంగా ఉంది. ఏ పని చేయమంటారు?",
            ])
        if language == "Telugu + English":
            return self._pick("status_te", [
                "Ikkaade unna, ready ga unna. Apps open cheyadam, screen explain cheyadam, reminders, leda tasks — em cheddam?",
                "MITRA 7 local ga run avuthundi. Nuvvu cheppina task cheyadaniki ready unna!",
            ])
        return self._pick("status_en", [
            "MITRA 7 is running locally on Windows. Ready to open apps, inspect your screen, manage tasks, or study together.",
            "All local systems ready. What would you like to tackle?",
        ])

    def app_opening(self, app: str, mode: str, language: str, completed: bool) -> str:
        if language == "Telugu":
            return f"{app} తెరిచాను." if completed else f"{app} తెరుస్తున్నాను."
        if language == "Telugu + English":
            if completed:
                return self._pick(f"app_open_te_{app}", [
                    f"Sure, {app} open chesanu.",
                    f"{app} open ayindi.",
                    f"Done! {app} mundu pettanu.",
                ])
            return f"Sure, {app} open chesthunna."
        if self.tone == "Formal" or mode in ("Professional", "Jarvis"):
            return self._pick(f"app_pro_{app}", [f"{app} is open and focused.", f"Switched to {app}."])
        return self._pick(f"app_en_{app}", [f"Sure, {app} is open.", f"Opened {app} for you.", f"Here is {app}."])

    def folder_opened(self, label: str, language: str) -> str:
        if language == "Telugu":
            return f"{label} ఫోల్డర్‌ను File Explorer లో తెరిచాను."
        if language == "Telugu + English":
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
        if language == "Telugu":
            return self._pick("unsup_te_s", [
                "ఈ ప్రశ్న కోసం స్థానిక Ollama మోడల్‌ను Settings లో ఆన్ చేయండి. యాప్స్, ఫైళ్లు, స్క్రీన్ OCR మరియు రిమైండర్‌లు ప్రస్తుతం పూర్తిగా local గా పనిచేస్తాయి.",
            ])
        if language == "Telugu + English":
            return self._pick("unsup_te", [
                "Ee request deterministic commands bayata undi. Local reasoning kosam Settings lo Ollama enable cheyyandi — MITRA cloud ki pampadu.",
                "Sorry, adi na instant commands bayata undi. Apps, files, screen OCR, reminders adugu — leda Settings lo local Ollama on chey!",
            ])
        return self._pick("unsup_en", [
            "That request goes beyond deterministic instant commands. Enable local Ollama in Settings for offline AI reasoning — MITRA never sends data to the cloud by default.",
            "I won't guess open-ended answers without a local model running. Ask me to control Windows apps, inspect your screen, manage files/projects, or start Ollama in Settings.",
        ])

    def capabilities_summary(self, language: str) -> str:
        if language in ("Telugu + English", "Telugu"):
            return (
                "MITRA 7 local ga work chesthundi (Windows edition, no cloud keys required):\n"
                "• Apps & Browser: \"Chrome open chey\", \"open whatsapp in chrome\", \"new tab in edge\", \"open portfolio in vscode\"\n"
                "• Multi-step WhatsApp: \"Open WhatsApp and open Sundari chat and send hi\" (explicit approval tho)\n"
                "• Screen Awareness: \"What is on my screen?\", \"నా స్క్రీన్ మీద ఏముందో చెప్పు\" (opt-in local UIA + OCR + optional vision)\n"
                "• Files & Autonomous Tasks: \"Downloads folder chupinchu\", \"Create a Python project folder and open it in VS Code\"\n"
                "• Memory & System: \"Remember that I prefer short Telugu explanations\", \"Volume తగ్గించు\", \"Time entha?\", \"Mitra stop\""
            )
        return (
            "MITRA 7 — Local-First Windows Personal AI Assistant (no paid APIs required):\n"
            "• Instant & Contextual Control: Open/close/switch apps, target-in-browser commands, tab actions, volume, media, time\n"
            "• Screen Awareness (opt-in): Active app detection, UIA tree, Windows OCR (+ optional Tesseract/local vision), lock/private-app pause\n"
            "• Local AI & Autonomy: Ollama Qwen3 profiles (1.7B/4B/8B), bounded task execution, independent verification, emergency stop\n"
            "• Memory & Proactive Alerts: 6-category SQLite semantic memory, feedback suggestions, low-battery/RAM/disk/reminder alerts\n"
            "• Safety: 4-level Permission Engine, SSRF protection, path/junction guards, secret redaction, task-bound expiring approvals"
        )
