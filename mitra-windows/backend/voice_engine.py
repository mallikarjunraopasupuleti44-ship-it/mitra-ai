"""MITRA 7 System-Wide Offline Voice Pipeline (pluggable STT/TTS, 9-state VoiceState FSM, barge-in).

Preserves all MITRA 6 fixes:
- Live multi-host-API mic probing (Default -> WASAPI shared -> DirectSound -> MME -> Windows WDM-KS)
- User-selectable microphone input device (`list_input_devices`, `set_input_device`)
- Adaptive noise-floor VAD (first ~250ms) + peak auto-gain normalization for quiet mics
- Real-time RMS/Peak diagnostics + 24-band FFT spectrum
- Click-to-submit, Hold push-to-talk (PTT), and background no-audio safety watchdog

Upgrades for MITRA 7:
- Explicit 9-state VoiceState FSM (IDLE, LISTENING_FOR_WAKE_WORD, LISTENING, TRANSCRIBING,
  THINKING, SPEAKING, EXECUTING, CANCELLED, ERROR) synced cleanly with UI phase strings
- Dedicated WakeWordDetector (openWakeWord custom model adapter + improved transcript detector)
- Pluggable offline STT/TTS adapters via `speech_backends.py` (never uses English-only `.en`
  Whisper model when Telugu/multilingual mode is selected; Google cloud STT disabled by default!)
- Immediate barge-in speech cancellation (English, Telugu, Tenglish stop phrases)
"""
from __future__ import annotations

import collections
import os
import re
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Any, Callable

from .contracts import CancellationToken, VoiceState
from .language_engine import is_barge_in_stop, normalize_command_text
from .speech_backends import (
    FasterWhisperSTT,
    IndicConformerSTT,
    TTSManager,
    WindowsSapiSTT,
    cached_whisper_models,
    select_whisper_model,
)
from .wake_word import WakeWordDetector

TARGET_RATE = 16000
BANDS = 24
PRE_ROLL_SECONDS = 0.45
CALIBRATION_SECONDS = 0.25
MIN_VAD_THRESHOLD = 0.0025
SILENT_PEAK_EPS = 0.0005
SILENCE_SUBMIT_SECONDS = 1.1
WAKE_SILENCE_SECONDS = 0.85
MAX_UTTERANCE_SECONDS = 12.0
NO_SPEECH_TIMEOUT_SECONDS = 7.0
FOLLOW_UP_SECONDS = 12.0
NO_AUDIO_MESSAGE = "No mic audio detected — select another microphone in Settings."

# Map MITRA 7 VoiceState enum to backward-compatible UI phase names
_FSM_TO_PHASE: dict[VoiceState, str] = {
    VoiceState.IDLE: "off",
    VoiceState.LISTENING_FOR_WAKE_WORD: "wakeListening",
    VoiceState.LISTENING: "recording",
    VoiceState.TRANSCRIBING: "processing",
    VoiceState.THINKING: "processing",
    VoiceState.SPEAKING: "speaking",
    VoiceState.EXECUTING: "processing",
    VoiceState.CANCELLED: "off",
    VoiceState.ERROR: "error",
}


def _check_windows_mic_privacy() -> str | None:
    if os.name != "nt":
        return None
    try:
        import winreg

        for subkey in (
            r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone",
            r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone\NonPackaged",
        ):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey) as k:
                    val, _ = winreg.QueryValueEx(k, "Value")
                    if str(val).strip().lower() == "deny":
                        return "deny"
            except OSError:
                continue
        return "allow"
    except Exception:
        return None


def _cached_whisper_model(preferred: str, language: str) -> str:
    return select_whisper_model(preferred, language, require_multilingual=False)


def _resample_to_16k(mono: Any, src_rate: int, np: Any) -> Any:
    if src_rate == TARGET_RATE or mono.size == 0:
        return mono.astype(np.float32, copy=False)
    dst_len = max(1, int(round(mono.size * (TARGET_RATE / float(src_rate)))))
    x_old = np.linspace(0.0, 1.0, num=mono.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=dst_len, endpoint=False)
    return np.interp(x_new, x_old, mono).astype(np.float32)


def _compute_spectrum_bands(mono_16k: Any, np: Any, n_bands: int = BANDS, gain: float = 0.35) -> list[float]:
    if mono_16k.size < 64:
        return [0.0] * n_bands
    seg = mono_16k[-1024:] if mono_16k.size > 1024 else mono_16k
    win = np.hanning(seg.size).astype(np.float32)
    spec = np.abs(np.fft.rfft(seg * win))
    freqs = np.fft.rfftfreq(seg.size, d=1.0 / TARGET_RATE)
    edges = np.geomspace(80.0, 7200.0, n_bands + 1)
    out: list[float] = []
    for i in range(n_bands):
        mask = (freqs >= edges[i]) & (freqs < edges[i + 1])
        if np.any(mask):
            val = float(np.sqrt(np.mean(spec[mask] ** 2)))
            norm = min(1.0, val * gain)
        else:
            norm = 0.0
        out.append(norm)
    return out


def normalize_audio_for_stt(audio: Any, np: Any) -> Any:
    """Peak-normalize quiet microphone audio with clipping guard for accurate Whisper STT."""
    if audio.size == 0:
        return audio
    centered = (audio - float(np.mean(audio))).astype(np.float32)
    peak = float(np.max(np.abs(centered)))
    if peak <= 0.0004:
        return centered
    if peak < 0.78:
        gain = min(45.0, 0.85 / peak)
        centered = np.clip(centered * gain, -0.98, 0.98).astype(np.float32)
    return centered


class NativeVoiceEngine:
    def __init__(
        self,
        on_command: Callable[[str], None],
        on_wake: Callable[[], None],
        on_stop: Callable[[], None],
        on_state: Callable[[dict[str, Any]], None],
        on_level: Callable[..., None],
    ) -> None:
        self.on_command = on_command
        self.on_wake = on_wake
        self.on_stop = on_stop
        self.on_state = on_state
        self.on_level = on_level

        # Adapters
        self.whisper_stt = FasterWhisperSTT(model_size="auto", language="auto")
        self.indic_stt = IndicConformerSTT()
        self.sapi_stt = WindowsSapiSTT()
        self.tts = TTSManager()
        self.wake_detector = WakeWordDetector()

        # Public state
        self.wake_enabled = False
        self.listening_command = False
        self.ptt_active = False
        self.speaking = False
        self.fsm_state = VoiceState.IDLE
        self.phase = "off"
        self.permission = "prompt"
        self.preferred_device = "auto"
        self.model_size = "auto"
        self.active_model_name = ""
        self.language = "auto"
        self.stt_provider = "auto"  # auto | faster-whisper | indic-conformer | windows-sapi
        self.tts_backend = "sapi"  # sapi | kokoro | indic_parler | edge
        self.live_text = ""
        self.last_transcript = ""
        self.error = ""
        self.notice = ""
        self.level = 0.0
        self.raw_rms = 0.0
        self.peak = 0.0
        self.noise_floor = 0.0
        self.vad_threshold = MIN_VAD_THRESHOLD
        self.sensitivity = 1.0
        self.levels: list[float] = [0.0] * BANDS
        self.device_label = "Default Microphone"
        self.engine_label = "faster-whisper (native offline)"
        self.spoken = True

        self._lock = threading.RLock()
        self._stt_backend = "whisper"
        self._stream: Any = None
        self._input_rate = TARGET_RATE
        self._pre_roll: collections.deque[Any] = collections.deque(maxlen=12)
        self._speech_buf: list[Any] = []
        self._turn_buf: list[Any] = []
        self._in_speech = False
        self._calibrating = False
        self._calib_samples: list[float] = []
        self._calib_seconds = 0.0
        self._speech_seconds = 0.0
        self._silence_seconds = 0.0
        self._session_peak = 0.0
        self._listen_started_at = 0.0
        self._follow_until = 0.0
        self._transcribe_busy = False
        self._paused_for_tts = False
        self._last_level_emit = 0.0
        self._session_id = 0
        self._model_lock = threading.Lock()
        self._speech_cancel = CancellationToken()

    # Backward-compat aliases
    @property
    def _whisper_model(self) -> Any:
        return self.whisper_stt._model

    @_whisper_model.setter
    def _whisper_model(self, val: Any) -> None:
        self.whisper_stt._model = val
        if val is None:
            self.whisper_stt.active_model_name = ""
            self.active_model_name = ""

    @property
    def enabled(self) -> bool:
        return self.wake_enabled or self.listening_command or self.ptt_active

    @property
    def issue(self) -> str:
        return self.error

    @issue.setter
    def issue(self, val: str) -> None:
        self.error = val

    def _set_fsm(self, state: VoiceState, phase_override: str | None = None) -> None:
        self.fsm_state = state
        self.phase = phase_override or _FSM_TO_PHASE.get(state, "off")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            live = self._stream is not None and (self.wake_enabled or self.listening_command or self.ptt_active)
            return {
                "enabled": self.wake_enabled,
                "wakeEnabled": self.wake_enabled,
                "micLive": live,
                "live": live,
                "voiceState": self.fsm_state.value,
                "phase": self.phase,
                "permission": self.permission,
                "speaking": self.speaking,
                "spoken": self.spoken,
                "selectedDevice": self.preferred_device,
                "modelSize": self.model_size,
                "activeModel": self.active_model_name,
                "cachedWhisperModels": cached_whisper_models(),
                "language": self.language,
                "sttProvider": self.stt_provider,
                "sttBackend": self._stt_backend,
                "ttsBackend": self.tts_backend,
                "ttsRate": self.tts.rate,
                "ttsVolume": self.tts.volume,
                "ttsProviders": self.tts.available_providers(),
                "wakeWord": self.wake_detector.status(),
                "sensitivity": self.sensitivity,
                "liveText": self.live_text,
                "lastTranscript": self.last_transcript,
                "error": self.error,
                "issue": self.error,
                "notice": self.notice,
                "micLevel": round(self.level, 3),
                "level": round(self.level, 3),
                "rawRms": round(self.raw_rms, 6),
                "peak": round(self.peak, 6),
                "noiseFloor": round(self.noise_floor, 6),
                "vadThreshold": round(self.vad_threshold, 6),
                "levels": [round(x, 3) for x in self.levels],
                "deviceLabel": self.device_label,
                "engine": self.engine_label,
            }

    def list_input_devices(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = [
            {
                "id": "auto",
                "name": "Auto (best live microphone)",
                "hostApi": "Auto",
                "channels": 0,
                "sampleRate": 0,
                "isDefault": True,
                "label": "Auto (best live microphone)",
            }
        ]
        try:
            import sounddevice as sd

            devices = sd.query_devices()
            hostapis = sd.query_hostapis()
            def_idx = sd.default.device[0] if sd.default.device is not None else -1
            for i, d in enumerate(devices):
                if int(d.get("max_input_channels", 0)) <= 0:
                    continue
                name = " ".join(str(d.get("name", "")).replace("\r", " ").replace("\n", " ").split())
                ha = str(hostapis[d["hostapi"]]["name"]) if d.get("hostapi") is not None else ""
                if "bthhfenum" in name.lower() and str(i) != self.preferred_device:
                    continue
                items.append(
                    {
                        "id": str(i),
                        "name": name,
                        "hostApi": ha,
                        "channels": int(d.get("max_input_channels", 1)),
                        "sampleRate": int(round(float(d.get("default_samplerate") or 44100))),
                        "isDefault": i == def_idx,
                        "label": f"{name} [{ha}]" + (" · Default" if i == def_idx else ""),
                    }
                )
        except Exception:
            pass
        return items

    def set_input_device(self, device_id: str | int | None) -> dict[str, Any]:
        raw = "auto" if device_id is None or str(device_id).strip() == "" else str(device_id).strip()
        if raw != "auto" and not raw.isdigit():
            raw = "auto"
        with self._lock:
            self.preferred_device = raw
            self.error = ""
            self.notice = ""
            was_wake = self.wake_enabled
            was_cmd = self.listening_command
        self._close_stream()
        if was_cmd:
            return self.start_listening()
        if was_wake:
            return self.set_wake_enabled(True)
        self._emit_state()
        return self.snapshot()

    def set_option(self, key: str, value: Any) -> dict[str, Any]:
        if key == "model_size" and str(value) in ("auto", "tiny", "base", "base.en", "small", "small.en", "medium", "large-v3-turbo"):
            self.model_size = str(value)
            self.whisper_stt.model_size = self.model_size
            self.whisper_stt.unload()
            self.active_model_name = ""
        elif key == "language":
            self.language = str(value)
            self.whisper_stt.language = self.language
        elif key == "stt_provider" and str(value) in ("auto", "faster-whisper", "indic-conformer", "windows-sapi"):
            self.stt_provider = str(value)
        elif key == "tts_backend" and str(value) in ("sapi", "kokoro", "indic_parler", "edge"):
            self.tts_backend = str(value)
            self.tts.backend = self.tts_backend
        elif key == "tts_voice":
            self.tts.voice_name = str(value or "")
        elif key == "tts_rate":
            self.tts.rate = max(-5, min(5, int(value)))
        elif key == "tts_volume":
            self.tts.volume = max(0, min(100, int(value)))
        elif key == "allow_online_edge":
            self.tts.allow_online_edge = str(value) in ("1", "true", "True")
        elif key == "spoken":
            self.spoken = str(value) in ("1", "true", "True")
        elif key == "sensitivity":
            self.sensitivity = max(0.3, min(2.0, float(value)))
            self.wake_detector.sensitivity = max(0.1, min(1.0, self.sensitivity * 0.6))
        elif key == "wake_threshold":
            self.wake_detector.threshold = max(0.1, min(0.95, float(value)))
        elif key == "mic_device":
            return self.set_input_device(str(value))
        self._emit_state()
        return self.snapshot()

    def _emit_state(self) -> None:
        try:
            self.on_state(self.snapshot())
        except Exception:
            pass

    def _emit_level(self, level: float, levels: list[float], raw_rms: float, peak: float) -> None:
        now = time.monotonic()
        if now - self._last_level_emit < 0.05:
            return
        self._last_level_emit = now
        try:
            self.on_level(level, levels, raw_rms, peak)
        except TypeError:
            try:
                self.on_level(level, levels)
            except TypeError:
                try:
                    self.on_level(level)
                except Exception:
                    pass
        except Exception:
            pass

    def _require_multilingual(self) -> bool:
        lang = (self.language or "auto").lower()
        return lang.startswith("te") or "telugu" in lang or lang == "multilingual"

    def _ensure_stt(self) -> str:
        """Load selected local STT backend cleanly; NEVER calls Google cloud speech in default local mode."""
        need_ml = self._require_multilingual()
        with self._model_lock:
            if self.stt_provider == "indic-conformer" and self.indic_stt.available():
                self._stt_backend = "indic-conformer"
                self.engine_label = "AI4Bharat IndicConformer (local)"
                return "indic-conformer"
            if self.stt_provider == "windows-sapi" and self.sapi_stt.available():
                self._stt_backend = "sapi"
                self.engine_label = "Windows System.Speech (offline)"
                return "sapi"
            if self.whisper_stt.available():
                try:
                    self.whisper_stt.model_size = self.model_size
                    self.whisper_stt.language = self.language
                    self.whisper_stt.load(require_multilingual=need_ml)
                    self.active_model_name = self.whisper_stt.active_model_name
                    self._stt_backend = "whisper"
                    self.engine_label = f"faster-whisper ({self.active_model_name}, {self.whisper_stt.device} {self.whisper_stt.compute_type})"
                    return "whisper"
                except Exception as exc:
                    if not self.sapi_stt.available():
                        raise RuntimeError(f"Offline STT failed: {exc}") from exc
            if self.sapi_stt.available():
                self._stt_backend = "sapi"
                self.engine_label = "Windows System.Speech (offline fallback)"
                return "sapi"
            raise RuntimeError("No local offline speech-to-text backend available.")

    def _open_input_stream(self) -> tuple[Any, int, str]:
        import numpy as np
        import sounddevice as sd

        try:
            devices = sd.query_devices()
        except Exception as exc:
            raise RuntimeError(f"Could not enumerate microphones: {exc}") from exc

        inputs = [(i, d) for i, d in enumerate(devices) if int(d.get("max_input_channels", 0)) > 0]
        if not inputs:
            raise RuntimeError("No physical microphone detected. Connect a microphone and try again.")

        privacy = _check_windows_mic_privacy()
        if privacy == "deny":
            self.permission = "denied"
            raise RuntimeError("Microphone access is disabled in Windows Settings → Privacy & security → Microphone.")

        hostapis = sd.query_hostapis()
        default_in_idx = sd.default.device[0] if sd.default.device is not None else -1
        default_name = ""
        if isinstance(default_in_idx, int) and 0 <= default_in_idx < len(devices):
            default_name = str(devices[default_in_idx].get("name", ""))
        default_stem = default_name.split("(")[0].strip().lower() or default_name.lower()

        candidates: list[tuple[int, int, int, Any, str]] = []
        seen_devs: set[tuple[int, int, int]] = set()

        def add_device(dev_idx: int, dev_info: dict[str, Any], prefer_16k: bool = False) -> None:
            ha_name = str(hostapis[dev_info["hostapi"]]["name"]) if dev_info.get("hostapi") is not None else ""
            max_ch = max(1, int(dev_info.get("max_input_channels", 1)))
            def_sr = int(round(float(dev_info.get("default_samplerate") or TARGET_RATE)))
            extra = sd.WasapiSettings(exclusive=False) if "WASAPI" in ha_name else None
            srs = [TARGET_RATE, def_sr, 48000, 44100] if prefer_16k else [def_sr, TARGET_RATE, 48000, 44100]
            chs = [1] if max_ch == 1 else [1, min(2, max_ch)]
            clean_name = " ".join(str(dev_info.get("name", "")).replace("\r", " ").replace("\n", " ").split())
            for sr in srs:
                for ch in chs:
                    key = (dev_idx, sr, ch)
                    if key in seen_devs:
                        continue
                    seen_devs.add(key)
                    candidates.append((dev_idx, sr, ch, extra, f"{clean_name} [{ha_name}]"))

        explicit = False
        if self.preferred_device != "auto" and self.preferred_device.isdigit():
            sel = int(self.preferred_device)
            if 0 <= sel < len(devices) and int(devices[sel].get("max_input_channels", 0)) > 0:
                explicit = True
                add_device(sel, devices[sel], prefer_16k=False)

        if isinstance(default_in_idx, int) and 0 <= default_in_idx < len(devices):
            add_device(default_in_idx, devices[default_in_idx], prefer_16k=True)

        if default_name:
            name_low = default_name.lower()
            for i, d in inputs:
                if i == default_in_idx:
                    continue
                dn = str(d.get("name", "")).lower()
                if dn == name_low or (default_stem and len(default_stem) >= 4 and default_stem in dn):
                    add_device(i, d, prefer_16k=False)

        other_mics = []
        for i, d in inputs:
            dn = str(d.get("name", "")).lower()
            if any(skip in dn for skip in ("voicemeeter", "bthhfenum", "sound mapper", "primary sound capture")):
                continue
            if i == default_in_idx:
                continue
            prio = 0 if "microphone array" in dn else (1 if "microphone" in dn else 2)
            other_mics.append((prio, i, d))
        for _prio, i, d in sorted(other_mics, key=lambda x: x[0]):
            add_device(i, d, prefer_16k=False)

        last_err: Exception | None = None
        fallback_stream: tuple[int, int, int, float, Any, str] | None = None

        for dev_idx, sr, ch, extra, label in candidates:
            try:
                if explicit and dev_idx == int(self.preferred_device):
                    stream = sd.InputStream(
                        device=dev_idx, samplerate=sr, channels=ch, dtype="float32",
                        blocksize=0, extra_settings=extra, callback=self._audio_callback,
                    )
                    stream.start()
                    self.permission = "granted"
                    return stream, sr, label

                probe_peaks: list[float] = []
                probe_frames = {"n": 0}

                def _probe_cb(indata: Any, frames: int, _ti: Any, _st: Any) -> None:
                    probe_frames["n"] += frames
                    probe_peaks.append(float(np.max(np.abs(indata))))

                pst = sd.InputStream(
                    device=dev_idx, samplerate=sr, channels=ch, dtype="float32",
                    blocksize=0, extra_settings=extra, callback=_probe_cb,
                )
                pst.start()
                time.sleep(0.28)
                pst.stop()
                pst.close()

                peak_val = max(probe_peaks) if probe_peaks else 0.0
                if probe_frames["n"] > 0 and peak_val >= 0.0002:
                    stream = sd.InputStream(
                        device=dev_idx, samplerate=sr, channels=ch, dtype="float32",
                        blocksize=0, extra_settings=extra, callback=self._audio_callback,
                    )
                    stream.start()
                    self.permission = "granted"
                    return stream, sr, label

                if probe_frames["n"] > 0 and (fallback_stream is None or peak_val > fallback_stream[3]):
                    fallback_stream = (dev_idx, sr, ch, peak_val, extra, label)
            except Exception as exc:
                last_err = exc
                continue

        if fallback_stream is not None:
            dev_idx, sr, ch, _pk, extra, label = fallback_stream
            stream = sd.InputStream(
                device=dev_idx, samplerate=sr, channels=ch, dtype="float32",
                blocksize=0, extra_settings=extra, callback=self._audio_callback,
            )
            stream.start()
            self.permission = "granted"
            return stream, sr, label

        if _check_windows_mic_privacy() == "deny":
            self.permission = "denied"
            raise RuntimeError("Microphone access is disabled in Windows Settings → Privacy & security → Microphone.")
        detail = str(last_err) if last_err else "No compatible audio stream found."
        raise RuntimeError(f"Could not open microphone ({detail}). Select another microphone in Settings → Voice.")

    def _ensure_stream_open(self) -> None:
        with self._lock:
            if self._stream is not None:
                return
        stream, sr, label = self._open_input_stream()
        with self._lock:
            self._stream = stream
            self._input_rate = sr
            self.device_label = label
            self._pre_roll = collections.deque(maxlen=max(4, int(PRE_ROLL_SECONDS * 16)))

    def _close_stream(self) -> None:
        with self._lock:
            st = self._stream
            self._stream = None
        if st is not None:
            try:
                st.stop()
                st.close()
            except Exception:
                pass
        with self._lock:
            self.level = 0.0
            self.raw_rms = 0.0
            self.peak = 0.0
            self.levels = [0.0] * BANDS
        self._emit_level(0.0, [0.0] * BANDS, 0.0, 0.0)

    def _reset_buffers(self, reset_calib: bool = False) -> None:
        with self._lock:
            self._speech_buf = []
            self._turn_buf = []
            self._in_speech = False
            self._speech_seconds = 0.0
            self._silence_seconds = 0.0
            self._session_peak = 0.0
            if reset_calib:
                self._calibrating = True
                self._calib_samples = []
                self._calib_seconds = 0.0
                self.noise_floor = 0.0
                self.vad_threshold = MIN_VAD_THRESHOLD

    def _start_watchdog(self, sid: int) -> None:
        def watch() -> None:
            while True:
                time.sleep(0.25)
                should_timeout = False
                with self._lock:
                    if sid != self._session_id or not self.listening_command:
                        return
                    if self.fsm_state != VoiceState.LISTENING:
                        continue
                    elapsed = time.monotonic() - self._listen_started_at
                    if elapsed >= NO_SPEECH_TIMEOUT_SECONDS and (not self._in_speech or self._session_peak < SILENT_PEAK_EPS):
                        self.listening_command = False
                        self.notice = NO_AUDIO_MESSAGE
                        self.error = NO_AUDIO_MESSAGE
                        self.live_text = ""
                        self._set_fsm(VoiceState.LISTENING_FOR_WAKE_WORD if self.wake_enabled else VoiceState.ERROR)
                        self._reset_buffers()
                        should_timeout = True
                if should_timeout:
                    if not self.wake_enabled:
                        self._close_stream()
                    self._emit_state()
                    return

        threading.Thread(target=watch, daemon=True).start()

    # --- Public Control API ---
    def start_listening(self) -> dict[str, Any]:
        with self._lock:
            self._session_id += 1
            sid = self._session_id
            self.error = ""
            self.notice = ""
            self.live_text = ""
            self.ptt_active = False
            self.listening_command = True
            self._listen_started_at = time.monotonic()
            self._follow_until = time.time() + 18.0
            self._reset_buffers(reset_calib=True)
            need_boot = self._stream is None or (self.whisper_stt._model is None and self._stt_backend == "whisper")
            if need_boot:
                self._set_fsm(VoiceState.LISTENING, "loading")
                self.live_text = "Starting microphone…"
            else:
                self._set_fsm(VoiceState.LISTENING)
        self._emit_state()

        if need_boot:
            def boot() -> None:
                try:
                    self._ensure_stream_open()
                    with self._lock:
                        if sid != self._session_id or not self.listening_command:
                            if not self.wake_enabled and not self.ptt_active:
                                self._close_stream()
                            return
                        self._listen_started_at = time.monotonic()
                        self._set_fsm(VoiceState.LISTENING)
                        self.live_text = "Loading local speech model…" if self.whisper_stt._model is None else ""
                    self._start_watchdog(sid)
                    self._emit_state()
                    self._ensure_stt()
                    with self._lock:
                        if sid == self._session_id and self.listening_command:
                            self.live_text = ""
                    self._emit_state()
                except Exception as exc:
                    with self._lock:
                        self.listening_command = False
                        self.error = str(exc)
                        self.notice = str(exc)
                        self.live_text = ""
                        self._set_fsm(VoiceState.ERROR)
                    self._emit_state()

            threading.Thread(target=boot, daemon=True).start()
        else:
            self._start_watchdog(sid)
        return self.snapshot()

    def stop_listening(self, submit_if_captured: bool = False) -> dict[str, Any]:
        with self._lock:
            self._session_id += 1
            was_listening = self.listening_command or self.ptt_active
            chunks = list(self._speech_buf) if self._speech_buf else list(self._turn_buf)
            peak_seen = self._session_peak
            self.listening_command = False
            self.ptt_active = False
            self.live_text = ""
            self._reset_buffers()

        if submit_if_captured and was_listening:
            total_samples = sum(c.size for c in chunks)
            if total_samples >= int(TARGET_RATE * 0.25) and peak_seen >= SILENT_PEAK_EPS:
                self._dispatch_transcription(chunks, is_command=True)
                return self.snapshot()
            with self._lock:
                self.error = NO_AUDIO_MESSAGE
                self.notice = NO_AUDIO_MESSAGE
                self._set_fsm(VoiceState.LISTENING_FOR_WAKE_WORD if self.wake_enabled and self._stream is not None else VoiceState.ERROR)
            if not self.wake_enabled:
                self._close_stream()
            self._emit_state()
            return self.snapshot()

        with self._lock:
            if self.wake_enabled and self._stream is not None:
                self._set_fsm(VoiceState.LISTENING_FOR_WAKE_WORD)
            else:
                self._set_fsm(VoiceState.CANCELLED if was_listening else VoiceState.IDLE)
        if not self.wake_enabled:
            self._close_stream()
        self._emit_state()
        return self.snapshot()

    def start_ptt(self) -> dict[str, Any]:
        with self._lock:
            self._session_id += 1
            sid = self._session_id
            self.error = ""
            self.notice = ""
            self.live_text = ""
            self.listening_command = False
            self.ptt_active = True
            self._listen_started_at = time.monotonic()
            self._reset_buffers(reset_calib=True)
            need_stream = self._stream is None
            self._set_fsm(VoiceState.LISTENING, "loading" if need_stream else "recording")
        self._emit_state()

        if need_stream:
            def boot() -> None:
                try:
                    self._ensure_stream_open()
                    with self._lock:
                        if sid != self._session_id or not self.ptt_active:
                            if not self.wake_enabled and not self.listening_command:
                                self._close_stream()
                            return
                        self._set_fsm(VoiceState.LISTENING)
                    self._emit_state()
                    self._ensure_stt()
                except Exception as exc:
                    with self._lock:
                        self.ptt_active = False
                        self.error = str(exc)
                        self.notice = str(exc)
                        self._set_fsm(VoiceState.ERROR)
                    self._emit_state()

            threading.Thread(target=boot, daemon=True).start()
        elif self.whisper_stt._model is None:
            threading.Thread(target=self._safe_ensure_stt, daemon=True).start()
        return self.snapshot()

    def stop_ptt(self) -> dict[str, Any]:
        with self._lock:
            was_ptt = self.ptt_active
            self.ptt_active = False
            chunks = list(self._speech_buf)
            peak_seen = self._session_peak
            self._reset_buffers()
        if not was_ptt:
            return self.snapshot()
        if chunks and peak_seen >= SILENT_PEAK_EPS:
            self._dispatch_transcription(chunks, is_command=True)
        else:
            with self._lock:
                self._session_id += 1
                self.error = NO_AUDIO_MESSAGE if chunks else ""
                self.notice = NO_AUDIO_MESSAGE if chunks else ""
                if self.wake_enabled and self._stream is not None:
                    self._set_fsm(VoiceState.LISTENING_FOR_WAKE_WORD)
                else:
                    self._set_fsm(VoiceState.ERROR if chunks else VoiceState.IDLE)
                self.live_text = ""
            if not self.wake_enabled:
                self._close_stream()
            self._emit_state()
        return self.snapshot()

    def set_wake_enabled(self, enabled: bool) -> dict[str, Any]:
        want = bool(enabled)
        if not want:
            with self._lock:
                self._session_id += 1
                self.wake_enabled = False
                self.listening_command = False
                self.ptt_active = False
                self.live_text = ""
                self.error = ""
                self.notice = ""
                self._reset_buffers()
                self._set_fsm(VoiceState.IDLE)
            self._close_stream()
            self._emit_state()
            return self.snapshot()

        with self._lock:
            self._session_id += 1
            sid = self._session_id
            self.wake_enabled = True
            self.error = ""
            self.notice = ""
            self.live_text = ""
            self._reset_buffers(reset_calib=True)
            need_boot = self._stream is None or (self.whisper_stt._model is None and self._stt_backend == "whisper")
            self._set_fsm(VoiceState.LISTENING_FOR_WAKE_WORD, "loading" if need_boot else "wakeListening")
        self._emit_state()

        if need_boot:
            def boot() -> None:
                try:
                    self._ensure_stream_open()
                    with self._lock:
                        if sid != self._session_id or not self.wake_enabled:
                            if not self.listening_command and not self.ptt_active:
                                self._close_stream()
                            return
                        if not self.listening_command and not self.ptt_active:
                            self._set_fsm(VoiceState.LISTENING_FOR_WAKE_WORD)
                    self._emit_state()
                    self._ensure_stt()
                except Exception as exc:
                    with self._lock:
                        self.wake_enabled = False
                        self.error = str(exc)
                        self.notice = str(exc)
                        self._set_fsm(VoiceState.ERROR)
                    self._emit_state()

            threading.Thread(target=boot, daemon=True).start()
        return self.snapshot()

    def emergency_stop(self) -> None:
        """Immediate speech & listening cancellation (independent of LLM availability)."""
        self.cancel_speech()
        self.stop_listening(submit_if_captured=False)
        with self._lock:
            self._set_fsm(VoiceState.CANCELLED)
        self._emit_state()

    def cancel_speech(self) -> None:
        self._speech_cancel.cancel("Interrupted.")
        self.tts.cancel()
        with self._lock:
            self.speaking = False
            self._paused_for_tts = False

    def unload_models(self) -> None:
        self.whisper_stt.unload()
        self.active_model_name = ""

    def start(self) -> None:
        self.set_wake_enabled(True)

    def stop(self) -> None:
        self.cancel_speech()
        self.set_wake_enabled(False)

    def trigger_manual(self) -> None:
        self.start_listening()

    def _safe_ensure_stt(self) -> None:
        try:
            self._ensure_stt()
        except Exception as exc:
            with self._lock:
                self.error = str(exc)
                self._set_fsm(VoiceState.ERROR)
            self._emit_state()

    def _audio_callback(self, indata: Any, _frames: int, _time_info: Any, _status: Any) -> None:
        if self._paused_for_tts:
            return
        if not (self.wake_enabled or self.listening_command or self.ptt_active):
            return
        import numpy as np

        mono = indata[:, 0] if indata.ndim == 2 and indata.shape[1] == 1 else np.mean(indata, axis=1)
        chunk_16k = _resample_to_16k(mono, self._input_rate, np)
        dur = chunk_16k.size / float(TARGET_RATE)

        # Optional custom OpenWakeWord neural model frame check
        if self.wake_enabled and not self.listening_command and not self.ptt_active:
            if self.wake_detector.check_audio_chunk(chunk_16k):
                with self._lock:
                    self.listening_command = True
                    self._listen_started_at = time.monotonic()
                    self._follow_until = time.time() + FOLLOW_UP_SECONDS
                    self._set_fsm(VoiceState.LISTENING, "wakeDetected")
                self.on_wake()
                self._start_watchdog(self._session_id)
                self._emit_state()
                return

        rms = float(np.sqrt(np.mean(chunk_16k * chunk_16k) + 1e-12))
        pk = float(np.max(np.abs(chunk_16k)))
        flush_chunks: list[Any] | None = None
        flush_is_cmd = False

        with self._lock:
            self.raw_rms = rms
            self.peak = pk
            if pk > self._session_peak:
                self._session_peak = pk

            if self._calibrating:
                self._calib_samples.append(rms)
                self._calib_seconds += dur
                if self._calib_seconds >= CALIBRATION_SECONDS:
                    sorted_s = sorted(self._calib_samples)
                    median_noise = sorted_s[len(sorted_s) // 2] if sorted_s else 0.0
                    self.noise_floor = median_noise
                    scale = max(0.55, 1.0 / max(0.5, self.sensitivity))
                    self.vad_threshold = max(MIN_VAD_THRESHOLD, median_noise * 2.8 * scale)
                    self._calibrating = False

            meter_gain = min(90.0, max(20.0, 0.42 / max(self.vad_threshold, 0.004))) * self.sensitivity
            level = min(1.0, max(0.0, (rms - self.noise_floor * 0.55) * meter_gain))
            spec_gain = min(1.2, max(0.22, meter_gain * 0.015))
            bands = _compute_spectrum_bands(chunk_16k, np, BANDS, gain=spec_gain)

            self.level = self.level * 0.45 + level * 0.55
            self.levels = [self.levels[i] * 0.48 + bands[i] * 0.52 for i in range(BANDS)]
            cur_level = self.level
            cur_levels = list(self.levels)

            if self.ptt_active:
                self._speech_buf.append(chunk_16k)
                self._speech_seconds += dur
                if self._speech_seconds >= 20.0:
                    flush_chunks = list(self._speech_buf)
                    self._reset_buffers()
                    self.ptt_active = False
                    flush_is_cmd = True
            elif self.listening_command or self.wake_enabled:
                if self.listening_command:
                    self._turn_buf.append(chunk_16k)
                    if len(self._turn_buf) > 220:
                        self._turn_buf = self._turn_buf[-220:]
                is_cmd = self.listening_command or (time.time() < self._follow_until)
                if not self._calibrating and rms > self.vad_threshold:
                    if not self._in_speech:
                        self._in_speech = True
                        self._speech_buf = list(self._pre_roll)
                        self._silence_seconds = 0.0
                        self._speech_seconds = 0.0
                    self._speech_buf.append(chunk_16k)
                    self._speech_seconds += dur
                    self._silence_seconds = 0.0
                    if self._speech_seconds >= MAX_UTTERANCE_SECONDS:
                        flush_chunks = list(self._speech_buf)
                        flush_is_cmd = is_cmd
                        self._reset_buffers()
                        if self.listening_command:
                            self.listening_command = False
                elif self._in_speech:
                    self._speech_buf.append(chunk_16k)
                    self._silence_seconds += dur
                    limit = SILENCE_SUBMIT_SECONDS if is_cmd else WAKE_SILENCE_SECONDS
                    if self._silence_seconds >= limit:
                        flush_chunks = list(self._speech_buf)
                        flush_is_cmd = is_cmd
                        self._reset_buffers()
                        if self.listening_command:
                            self.listening_command = False
                else:
                    self._pre_roll.append(chunk_16k)

        self._emit_level(cur_level, cur_levels, rms, pk)
        if flush_chunks:
            self._dispatch_transcription(flush_chunks, is_command=flush_is_cmd)

    def _dispatch_transcription(self, chunks: list[Any], is_command: bool) -> None:
        if self._transcribe_busy:
            return
        total_samples = sum(c.size for c in chunks)
        if total_samples < int(TARGET_RATE * 0.22):
            with self._lock:
                self._set_fsm(VoiceState.LISTENING_FOR_WAKE_WORD if self.wake_enabled else VoiceState.IDLE)
            if not self.wake_enabled:
                self._close_stream()
            self._emit_state()
            return

        with self._lock:
            self._transcribe_busy = True
            if is_command:
                self._set_fsm(VoiceState.TRANSCRIBING)
                self.live_text = "Transcribing…"
        if is_command:
            self._emit_state()

        def work() -> None:
            try:
                import numpy as np

                backend = self._ensure_stt()
                audio = normalize_audio_for_stt(np.concatenate(chunks, axis=0).astype(np.float32), np)
                text = self._transcribe_audio(audio, backend, np)
                self._handle_transcript(text, is_command)
            except Exception as exc:
                with self._lock:
                    self.error = str(exc)
                    self.live_text = ""
                    self._set_fsm(VoiceState.ERROR if is_command else (VoiceState.LISTENING_FOR_WAKE_WORD if self.wake_enabled else VoiceState.IDLE))
                self._emit_state()
            finally:
                with self._lock:
                    self._transcribe_busy = False
                if not self.wake_enabled and not self.listening_command and not self.ptt_active and not self.speaking:
                    self._close_stream()
                    with self._lock:
                        if self.fsm_state != VoiceState.ERROR:
                            self._set_fsm(VoiceState.IDLE)
                    self._emit_state()

        threading.Thread(target=work, daemon=True).start()

    def _transcribe_audio(self, audio: Any, backend: str, np: Any) -> str:
        if backend == "whisper":
            return self.whisper_stt.transcribe(audio, require_multilingual=self._require_multilingual())
        if backend == "indic-conformer":
            return self.indic_stt.transcribe(audio, language="te")
        return self.sapi_stt.transcribe(audio, np)

    def _handle_transcript(self, text: str, is_command: bool) -> None:
        cleaned = (text or "").strip()
        if cleaned.lower().strip(".!?, ") in ("", "you", "thank you", "thanks for watching", "subtitle", "subtitles"):
            with self._lock:
                self.live_text = ""
                if is_command:
                    self._set_fsm(VoiceState.LISTENING_FOR_WAKE_WORD if self.wake_enabled else VoiceState.IDLE)
            self._emit_state()
            return

        # Keep verbatim original transcription; normalized form available separately via language_engine
        _norm = normalize_command_text(cleaned)
        with self._lock:
            self.last_transcript = _norm["original"]
            self.live_text = ""
            self.notice = ""
            self.error = ""

        # Barge-in emergency stop across English, Telugu, and Tenglish
        if is_barge_in_stop(cleaned):
            self.cancel_speech()
            with self._lock:
                self.listening_command = False
                self._follow_until = 0.0
                self._set_fsm(VoiceState.LISTENING_FOR_WAKE_WORD if self.wake_enabled else VoiceState.CANCELLED)
            self.on_stop()
            self._emit_state()
            return

        if is_command or time.time() < self._follow_until:
            with self._lock:
                self.listening_command = False
                self._set_fsm(VoiceState.EXECUTING if is_command else (VoiceState.LISTENING_FOR_WAKE_WORD if self.wake_enabled else VoiceState.IDLE))
            self.on_command(cleaned)
            self._emit_state()
            return

        triggered, after = self.wake_detector.check_transcript(cleaned)
        if triggered:
            with self._lock:
                self._set_fsm(VoiceState.LISTENING, "wakeDetected")
            self.on_wake()
            self._emit_state()
            if after:
                with self._lock:
                    self._set_fsm(VoiceState.EXECUTING)
                self.on_command(after)
            else:
                with self._lock:
                    self.listening_command = True
                    self._listen_started_at = time.monotonic()
                    self._follow_until = time.time() + self.wake_detector.activation_timeout_seconds
                    self._set_fsm(VoiceState.LISTENING)
                self._start_watchdog(self._session_id)
            self._emit_state()

    def speak(self, text: str, voice_name: str = "") -> None:
        if not self.spoken or not (text or "").strip():
            return
        self.cancel_speech()
        token = CancellationToken()
        self._speech_cancel = token
        if voice_name:
            self.tts.voice_name = voice_name
        self.tts.backend = self.tts_backend

        def worker() -> None:
            with self._lock:
                self.speaking = True
                self._paused_for_tts = True
                self._reset_buffers()
                prev_state = self.fsm_state
                self._set_fsm(VoiceState.SPEAKING)
            self._emit_state()
            try:
                self.tts.speak_blocking(text, cancel_token=token)
            finally:
                time.sleep(0.22)
                with self._lock:
                    self.speaking = False
                    self._paused_for_tts = False
                    if self.wake_enabled:
                        self._set_fsm(VoiceState.LISTENING_FOR_WAKE_WORD)
                    elif self.listening_command or self.ptt_active:
                        self._set_fsm(VoiceState.LISTENING)
                    elif prev_state == VoiceState.ERROR:
                        self._set_fsm(VoiceState.ERROR)
                    else:
                        self._set_fsm(VoiceState.IDLE)
                self._emit_state()

        threading.Thread(target=worker, daemon=True).start()
