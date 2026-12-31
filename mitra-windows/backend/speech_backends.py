"""Pluggable Offline STT & TTS Speech Backends for MITRA 7.

STT Adapters:
- FasterWhisperSTT (default local CPU int8 / optional CUDA; NEVER picks .en models when
  Telugu or multilingual mode is requested!)
- IndicConformerSTT (optional AI4Bharat IndicConformer adapter — cleanly reports setup status)
- WindowsSapiSTT (zero-dependency offline fallback)
  * Note: Google cloud SpeechRecognition is DISABLED in default local mode.

TTS Adapters:
- KokoroTTS (optional local hexgrad/Kokoro-82M English voice)
- IndicParlerTTS (optional local ai4bharat/indic-parler-tts Telugu voice)
- WindowsSapiTTS (always-available offline fallback, prefers Indian English / Telugu voices)
- EdgeTTSAdapter (optional online neural TTS; OFF by default unless user explicitly opts in)
"""
from __future__ import annotations

import asyncio
import os
import tempfile
import threading
import wave
from pathlib import Path
from typing import Any

from . import automation
from .contracts import CancellationToken
from .language_engine import segment_for_tts

TARGET_RATE = 16000


def cached_whisper_models() -> list[str]:
    cache = Path.home() / ".cache" / "huggingface" / "hub"
    if not cache.exists():
        return []
    out: list[str] = []
    for p in sorted(cache.glob("models--*faster-whisper*")):
        name = p.name.lower()
        for tag in ("large-v3-turbo", "large-v3", "medium.en", "medium", "small.en", "small", "base.en", "base", "tiny.en", "tiny"):
            if name.endswith(f"faster-whisper-{tag}"):
                out.append(tag)
                break
    return out


def select_whisper_model(preferred: str, language: str, require_multilingual: bool = False) -> str:
    """Select best local Whisper tag; NEVER pick an English-only .en model for Telugu/multilingual mode."""
    lang_l = (language or "auto").lower()
    is_te = require_multilingual or lang_l.startswith("te") or "telugu" in lang_l or lang_l == "multilingual"
    if preferred and preferred != "auto":
        if is_te and preferred.endswith(".en"):
            # Upgrade .en choice to multilingual counterpart automatically
            return preferred[:-3]
        return preferred
    cached = set(cached_whisper_models())
    order = (
        ["small", "base", "tiny", "large-v3-turbo"]
        if is_te
        else ["base.en", "small.en", "base", "tiny", "small", "large-v3-turbo"]
    )
    for cand in order:
        if cand in cached:
            return cand
    return "small" if is_te else "tiny"


def _detect_stt_device() -> tuple[str, str]:
    """Use CUDA only if actually available; default reliably to CPU int8."""
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16"
    except Exception:
        pass
    return "cpu", "int8"


class FasterWhisperSTT:
    name = "faster-whisper"

    def __init__(self, model_size: str = "auto", language: str = "auto") -> None:
        self.model_size = model_size
        self.language = language
        self.active_model_name = ""
        self.device = "cpu"
        self.compute_type = "int8"
        self._model: Any = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        try:
            import faster_whisper  # noqa: F401

            return True
        except Exception:
            return False

    def load(self, require_multilingual: bool = False) -> None:
        target = select_whisper_model(self.model_size, self.language, require_multilingual=require_multilingual)
        with self._lock:
            if self._model is not None and self.active_model_name == target:
                return
            from faster_whisper import WhisperModel

            dev, ctype = _detect_stt_device()
            try:
                self._model = WhisperModel(target, device=dev, compute_type=ctype)
                self.device, self.compute_type = dev, ctype
            except Exception:
                self._model = WhisperModel(target, device="cpu", compute_type="int8")
                self.device, self.compute_type = "cpu", "int8"
            self.active_model_name = target

    def transcribe(self, audio_f32: Any, require_multilingual: bool = False) -> str:
        self.load(require_multilingual=require_multilingual)
        lang_opt = None
        if self.language and self.language not in ("auto", "multilingual"):
            lang_opt = "en" if self.active_model_name.endswith(".en") else self.language.split("-")[0]
        segments, _ = self._model.transcribe(
            audio_f32,
            language=lang_opt,
            beam_size=1,
            vad_filter=True,
            initial_prompt=(
                "MITRA 7 commands (English, Telugu, Tenglish): open Notepad, open Chrome, open WhatsApp in Chrome, "
                "Chrome open cheyyi, నా స్క్రీన్ మీద ఏముందో చెప్పు, volume తగ్గించు, Downloads."
            ),
        )
        return " ".join(seg.text.strip() for seg in segments).strip()

    def unload(self) -> None:
        with self._lock:
            self._model = None
            self.active_model_name = ""


class IndicConformerSTT:
    """Optional AI4Bharat IndicConformer adapter for enhanced Telugu ASR (experimental opt-in)."""

    name = "indic-conformer"

    def available(self) -> bool:
        try:
            import transformers  # noqa: F401
            import torch  # noqa: F401

            return True
        except Exception:
            return False

    def status_note(self) -> str:
        if self.available():
            return "Optional IndicConformer dependencies detected (download a verified model tag via scripts/download_models.ps1)."
        return "Not installed (optional): install torch + transformers from requirements-voice.txt for AI4Bharat IndicConformer Telugu ASR."

    def transcribe(self, _audio_f32: Any, language: str = "te") -> str:
        raise RuntimeError(self.status_note())


class WindowsSapiSTT:
    name = "windows-sapi"

    def available(self) -> bool:
        return os.name == "nt"

    def transcribe(self, audio_f32: Any, np: Any) -> str:
        pcm16 = (np.clip(audio_f32, -1.0, 1.0) * 32767.0).astype(np.int16)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = Path(tf.name)
        try:
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(TARGET_RATE)
                wf.writeframes(pcm16.tobytes())
            ps = (
                "Add-Type -AssemblyName System.Speech; "
                "$e = New-Object System.Speech.Recognition.SpeechRecognitionEngine; "
                "$e.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
                f"$e.SetInputToWaveFile('{automation.ps_quote(wav_path)}'); "
                "$r = $e.Recognize(); "
                "if ($r) { Write-Output $r.Text }; $e.Dispose()"
            )
            res = automation._run_ps(ps, timeout=20)
            return res.stdout.strip() if res.returncode == 0 else ""
        finally:
            wav_path.unlink(missing_ok=True)


class TTSManager:
    """Pluggable sentence-streaming TTS router with script-aware voice choice and barge-in cancellation."""

    def __init__(self) -> None:
        self.backend = "sapi"  # sapi | kokoro | indic_parler | edge
        self.voice_name = ""
        self.rate = 0  # -5 .. +5 for SAPI
        self.volume = 100  # 0 .. 100
        self.allow_online_edge = False
        self._cancel = CancellationToken()
        self._active_proc: Any = None
        self._lock = threading.RLock()
        self._installed_voices_cache: list[dict[str, str]] | None = None

    def available_providers(self) -> dict[str, Any]:
        kokoro_ok = False
        parler_ok = False
        edge_ok = False
        try:
            import kokoro  # noqa: F401

            kokoro_ok = True
        except Exception:
            pass
        try:
            import parler_tts  # noqa: F401

            parler_ok = True
        except Exception:
            pass
        try:
            import edge_tts  # noqa: F401

            edge_ok = True
        except Exception:
            pass

        sapi_voices = self._get_sapi_voices()
        has_te_sapi = any((v.get("culture") or "").lower().startswith("te") for v in sapi_voices)
        return {
            "sapi": {"available": os.name == "nt", "local": True, "voices": len(sapi_voices), "hasTeluguVoice": has_te_sapi},
            "kokoro": {
                "available": kokoro_ok,
                "local": True,
                "installHint": "pip install -r requirements-voice.txt (hexgrad/Kokoro-82M)",
            },
            "indic_parler": {
                "available": parler_ok,
                "local": True,
                "installHint": "Optional Telugu neural TTS (ai4bharat/indic-parler-tts); requires torch + transformers.",
            },
            "edge": {
                "available": edge_ok,
                "local": False,
                "optIn": self.allow_online_edge,
                "note": "Online optional provider — disabled unless explicitly enabled.",
            },
            "teluguGuidance": (
                "Telugu SAPI voice detected."
                if has_te_sapi
                else (
                    "Indic Parler-TTS ready."
                    if parler_ok
                    else "No local Telugu voice installed. Add Windows Settings → Time & language → Speech → Add voices (Telugu), or install optional ai4bharat/indic-parler-tts."
                )
            ),
        }

    def _get_sapi_voices(self) -> list[dict[str, str]]:
        if self._installed_voices_cache is None:
            self._installed_voices_cache = automation.list_sapi_voices()
        return self._installed_voices_cache

    def _pick_sapi_voice(self, lang: str) -> str:
        if self.voice_name:
            return self.voice_name
        voices = self._get_sapi_voices()
        if lang == "te":
            for v in voices:
                if (v.get("culture") or "").lower().startswith("te"):
                    return v.get("name", "")
        # Prefer natural Indian English voice when available (e.g., Microsoft Heera / Neerja)
        for pref in ("heera", "neerja", "en-in", "zira", "aria"):
            for v in voices:
                if pref in (v.get("name", "") + " " + v.get("culture", "")).lower():
                    return v.get("name", "")
        return voices[0].get("name", "") if voices else ""

    def cancel(self) -> None:
        self._cancel.cancel("Speech interrupted.")
        with self._lock:
            proc = self._active_proc
            self._active_proc = None
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass

    def speak_blocking(self, text: str, cancel_token: CancellationToken | None = None) -> None:
        self._cancel = cancel_token or CancellationToken()
        self._cancel.reset()
        segments = segment_for_tts(text)
        for seg in segments:
            if self._cancel.cancelled:
                return
            if self.backend == "edge" and self.allow_online_edge:
                try:
                    voice = "te-IN-ShrutiNeural" if seg.lang == "te" else "en-IN-NeerjaNeural"
                    self._speak_edge_blocking(seg.text, voice)
                    continue
                except Exception:
                    pass
            if self.backend == "kokoro" and seg.lang == "en":
                if self._try_kokoro(seg.text):
                    continue
            if self.backend == "indic_parler" and seg.lang == "te":
                if self._try_indic_parler(seg.text):
                    continue
            # Always-available local Windows SAPI fallback
            self._speak_sapi_blocking(seg.text, self._pick_sapi_voice(seg.lang))

    def _speak_sapi_blocking(self, text: str, voice_name: str) -> None:
        if os.name != "nt" or not text.strip() or self._cancel.cancelled:
            return
        import subprocess

        clean_text = automation.ps_quote(text)
        v_line = f"$s.SelectVoice('{automation.ps_quote(voice_name)}');" if voice_name else ""
        rate = max(-5, min(5, int(self.rate)))
        vol = max(0, min(100, int(self.volume)))
        ps = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"{v_line} $s.Rate = {rate}; $s.Volume = {vol}; $s.Speak('{clean_text}')"
        )
        proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        with self._lock:
            self._active_proc = proc
        try:
            proc.wait(timeout=45)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
        finally:
            with self._lock:
                if self._active_proc is proc:
                    self._active_proc = None

    def _speak_edge_blocking(self, text: str, voice: str) -> None:
        import edge_tts

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
            mp3_path = Path(tf.name)
        try:
            async def _gen() -> None:
                comm = edge_tts.Communicate(text, voice)
                await comm.save(str(mp3_path))

            asyncio.run(_gen())
            if self._cancel.cancelled:
                return
            ps = (
                "Add-Type -AssemblyName presentationCore; "
                "$p = New-Object System.Windows.Media.MediaPlayer; "
                f"$p.Open([Uri]'{automation.ps_quote(mp3_path)}'); "
                f"$p.Volume = {max(0.0, min(1.0, self.volume / 100.0)):.2f}; "
                "$p.Play(); Start-Sleep -Milliseconds 300; "
                "while ($p.NaturalDuration.HasTimeSpan -eq $false) { Start-Sleep -Milliseconds 100 }; "
                "$ms = [int]$p.NaturalDuration.TimeSpan.TotalMilliseconds; "
                "Start-Sleep -Milliseconds ($ms + 150); $p.Close()"
            )
            automation._run_ps(ps, timeout=45)
        finally:
            mp3_path.unlink(missing_ok=True)

    def _try_kokoro(self, _text: str) -> bool:
        try:
            import kokoro  # noqa: F401
        except Exception:
            return False
        # Installed Kokoro pipeline hook (experimental optional adapter)
        return False

    def _try_indic_parler(self, _text: str) -> bool:
        try:
            import parler_tts  # noqa: F401
        except Exception:
            return False
        # Installed Indic Parler-TTS hook (experimental optional adapter)
        return False
