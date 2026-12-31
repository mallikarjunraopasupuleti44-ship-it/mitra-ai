"""MITRA 7 Voice FSM, WakeWord, Multilingual STT/TTS & Barge-In tests (offline)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.contracts import VoiceState  # noqa: E402
from backend.language_engine import (  # noqa: E402
    detect_script_profile,
    is_barge_in_stop,
    normalize_command_text,
    segment_for_tts,
)
from backend.speech_backends import TTSManager, select_whisper_model  # noqa: E402
from backend.voice_engine import NativeVoiceEngine  # noqa: E402
from backend.wake_word import WakeWordDetector  # noqa: E402


class VoiceTests(unittest.TestCase):
    def test_whisper_never_picks_english_only_for_telugu(self) -> None:
        with patch("backend.speech_backends.cached_whisper_models", return_value=["base.en", "small.en", "small"]):
            self.assertEqual(select_whisper_model("auto", "te-IN"), "small")
            self.assertEqual(select_whisper_model("base.en", "te-IN"), "base")
            self.assertEqual(select_whisper_model("small.en", "multilingual", require_multilingual=True), "small")
            self.assertEqual(select_whisper_model("auto", "en-IN"), "base.en")

    def test_wake_word_honesty_debounce_and_false_triggers(self) -> None:
        ww = WakeWordDetector(debounce_seconds=1.5)
        st = ww.status()
        self.assertFalse(st["customModelLoaded"])
        self.assertEqual(st["backend"], "transcript")

        # False triggers ignored
        self.assertEqual(ww.check_transcript("We studied mitochondria in biology"), (False, ""))
        self.assertEqual(ww.check_transcript("Metropolitan traffic report"), (False, ""))

        # Valid trigger + inline command
        trig, rem = ww.check_transcript("Hey Mitra open Chrome")
        self.assertTrue(trig)
        self.assertEqual(rem, "open Chrome")

        # Immediate repeat blocked by debounce
        self.assertEqual(ww.check_transcript("Hey Mitra"), (False, ""))

    def test_language_engine_preserves_tokens_and_segments_tts(self) -> None:
        norm = normalize_command_text("Please open Report_Final.PDF and visit https://Example.COM/Docs")
        self.assertIn("Report_Final.PDF", norm["original"])
        self.assertIn("Report_Final.PDF", norm["normalized"])
        self.assertIn("https://Example.COM/Docs", norm["normalized"])

        prof = detect_script_profile("నా స్క్రీన్ మీద ఏముందో explain cheyyi")
        self.assertTrue(prof["hasTeluguScript"])
        self.assertTrue(prof["requiresMultilingualSTT"])

        segs = segment_for_tts("మీ సిస్టమ్ బాగుంది. CPU usage is 12%.")
        langs = [s.lang for s in segs]
        self.assertIn("te", langs)
        self.assertIn("en", langs)

    def test_barge_in_english_telugu_tenglish(self) -> None:
        for phrase in ("stop", "Mitra stop", "wait", "ఆపు", "ఒక్క నిమిషం", "aapu"):
            self.assertTrue(is_barge_in_stop(phrase), f"Expected barge-in match for: {phrase}")
        self.assertFalse(is_barge_in_stop("Open Chrome and explain Java"))

    def test_voice_fsm_and_tts_honesty(self) -> None:
        stops: list[int] = []
        states: list[str] = []
        ve = NativeVoiceEngine(
            on_command=lambda _t: None,
            on_wake=lambda: None,
            on_stop=lambda: stops.append(1),
            on_state=lambda s: states.append(s.get("voiceState", "")),
            on_level=lambda *_a: None,
        )
        self.assertEqual(ve.fsm_state, VoiceState.IDLE)
        ve._set_fsm(VoiceState.LISTENING_FOR_WAKE_WORD)
        self.assertEqual(ve.snapshot()["voiceState"], "LISTENING_FOR_WAKE_WORD")
        ve._handle_transcript("ఒక్క నిమిషం", is_command=True)
        self.assertEqual(len(stops), 1)
        ve.emergency_stop()
        self.assertEqual(ve.fsm_state, VoiceState.CANCELLED)

        tts_provs = TTSManager().available_providers()
        self.assertIn("teluguGuidance", tts_provs)
        self.assertFalse(tts_provs["edge"]["optIn"])


if __name__ == "__main__":
    unittest.main()
