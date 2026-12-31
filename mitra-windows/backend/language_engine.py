"""Multilingual Telugu / English / Tenglish Language Engine for MITRA 7.

Preserves original transcription verbatim while producing a separate normalized
command representation that never destroys filenames, paths, URLs, or code tokens.
Also segments mixed Telugu-English text by script for voice selection in TTS.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .core import clean, words

_TELUGU_CHAR_RE = re.compile(r"[\u0C00-\u0C7F]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_TECH_TOKEN_RE = re.compile(r"(?:https?://\S+|[A-Za-z0-9_./\\-]+\.[A-Za-z0-9]{1,8}|[A-Za-z_][A-Za-z0-9_]*\(\))")

_TENGLISH_MARKERS = re.compile(
    r"\b(chey|cheyyi|cheyi|cheyyandi|chesi|cheddam|cheppu|cheppandi|chupinchu|chuddam|"
    r"naaku|naku|naa|repu|ivvala|ee|oka|ekkada|undi|undo|enti|kavali|penchu|tagginchu|"
    r"pettu|pampu|teesuko|teeskora|vellu|aapu|avunu|vaddhu|vaddu|chesthunnav|chestunnav|"
    r"ardham|enduku|gurinchi|taruvatha|tarvata|inka|mariyu|kotha|bagunnava|ela|unnav|"
    r"chudandi|cheyali|oka nimisham)\b",
    re.IGNORECASE,
)

# Common Telugu-script command phrase hints mapped alongside preserved original text
_TELUGU_PHRASE_MAP: list[tuple[str, str]] = [
    ("నా స్క్రీన్ మీద ఏముందో చెప్పు", "what is on my screen"),
    ("స్క్రీన్ మీద ఏముందో", "what is on my screen"),
    ("స్క్రీన్ చూపించు", "read screen"),
    ("వాల్యూమ్ తగ్గించు", "volume down"),
    ("సిస్టమ్ వాల్యూమ్ తగ్గించు", "volume down"),
    ("వాల్యూమ్ పెంచు", "volume up"),
    ("సిస్టమ్ వాల్యూమ్ పెంచు", "volume up"),
    ("ఆపు", "stop"),
    ("ఒక్క నిమిషం", "wait"),
    ("డౌన్లోడ్స్ ఫోల్డర్ లో ఉన్న PDF files చూపించు", "find pdf in downloads"),
    ("డౌన్లోడ్స్", "downloads"),
    ("ఫోల్డర్ ఓపెన్ చేయి", "open folder"),
    ("ఓపెన్ చేయి", "open"),
    ("ఓపెన్ చెయ్", "open"),
    ("ఓపెన్ చెయ్యి", "open"),
    ("తెలుగులో explain", "explain in telugu"),
    ("ఎక్స్ప్లెయిన్ చేయి", "explain"),
    ("చూపించు", "show"),
]

# Common ASR mis-hearings for Indian English / Telugu commands
_PRONUNCIATION_FIXES: dict[str, str] = {
    "what's app": "whatsapp",
    "whats app": "whatsapp",
    "what app": "whatsapp",
    "you tube": "youtube",
    "v s code": "vscode",
    "vs code": "vscode",
    "google chrome": "google chrome",
    "note pad": "notepad",
    "mithra": "mitra",
    "meethra": "mitra",
    "mytra": "mitra",
}


@dataclass(frozen=True)
class ScriptSegment:
    text: str
    lang: str  # "te" | "en"


def detect_script_profile(text: str) -> dict[str, Any]:
    s = clean(text)
    te_count = len(_TELUGU_CHAR_RE.findall(s))
    la_count = len(_LATIN_CHAR_RE.findall(s))
    has_te = te_count > 0
    has_tenglish = bool(_TENGLISH_MARKERS.search(s))
    if has_te and la_count == 0:
        primary = "te"
    elif has_te:
        primary = "te-en"
    elif has_tenglish:
        primary = "tenglish"
    else:
        primary = "en"
    return {
        "primary": primary,
        "hasTeluguScript": has_te,
        "hasTenglishMarkers": has_tenglish,
        "teluguChars": te_count,
        "latinChars": la_count,
        "requiresMultilingualSTT": has_te or has_tenglish,
    }


def normalize_command_text(original: str) -> dict[str, Any]:
    """Preserve original transcription and build a separate safe normalized representation."""
    raw = clean(original)
    # Protect filenames, URLs, and function tokens from accidental lowercasing/rewrite
    protected: dict[str, str] = {}

    def _stash(m: re.Match[str]) -> str:
        tok = f"__MITRA_TOK_{len(protected)}__"
        protected[tok] = m.group(0)
        return tok

    working = _TECH_TOKEN_RE.sub(_stash, raw)
    low = working.lower()
    for bad, good in _PRONUNCIATION_FIXES.items():
        low = re.sub(rf"\b{re.escape(bad)}\b", good, low)

    # Restore exact technical tokens/filenames intact
    for tok, val in protected.items():
        low = low.replace(tok.lower(), val)

    # Check Telugu-script canonical hint without overwriting original
    canonical_hint = ""
    for te_phrase, en_hint in _TELUGU_PHRASE_MAP:
        if te_phrase in raw:
            canonical_hint = en_hint
            break

    profile = detect_script_profile(raw)
    return {
        "original": raw,
        "normalized": clean(low),
        "words": words(low),
        "preservedTokens": list(protected.values()),
        "teluguCommandHint": canonical_hint,
        "scriptProfile": profile,
    }


def segment_for_tts(text: str) -> list[ScriptSegment]:
    """Split mixed Telugu-English response into ordered script segments for per-language voice routing."""
    s = clean(text)
    if not s:
        return []
    if not _TELUGU_CHAR_RE.search(s):
        return [ScriptSegment(text=s, lang="en")]
    if not _LATIN_CHAR_RE.search(s):
        return [ScriptSegment(text=s, lang="te")]

    # Group contiguous word chunks by dominant script to avoid choppy single-char switching
    tokens = s.split()
    segments: list[ScriptSegment] = []
    cur_lang = ""
    cur_words: list[str] = []

    for tok in tokens:
        has_te = bool(_TELUGU_CHAR_RE.search(tok))
        has_la = bool(_LATIN_CHAR_RE.search(tok))
        tok_lang = "te" if has_te else ("en" if has_la else (cur_lang or "en"))
        if tok_lang != cur_lang and cur_words:
            segments.append(ScriptSegment(text=" ".join(cur_words), lang=cur_lang))
            cur_words = []
        cur_lang = tok_lang
        cur_words.append(tok)

    if cur_words:
        segments.append(ScriptSegment(text=" ".join(cur_words), lang=cur_lang or "en"))
    return segments


def is_barge_in_stop(text: str) -> bool:
    """Detect emergency stop / wait phrases across English, Telugu, and Tenglish."""
    q = words(text)
    if q in (
        "stop", "wait", "cancel", "pause", "mitra stop", "stop mitra", "cancel mitra",
        "stop speaking", "be quiet", "quiet", "aapu", "mitra aapu", "oka nimisham",
        "ఆపు", "మిత్ర ఆపు", "ఒక్క నిమిషం", "ఆగండి", "ఆగు",
    ):
        return True
    return bool(re.search(r"\b(mitra stop|stop mitra|cancel mitra|mitra aapu|oka nimisham)\b|ఆపు|ఒక్క నిమిషం", text or "", re.IGNORECASE))
