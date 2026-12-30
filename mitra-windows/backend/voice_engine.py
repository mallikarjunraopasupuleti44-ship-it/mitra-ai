"""System-wide offline voice pipeline for Windows (works in native shell and minimized to tray).

Features:
- Thread-safe microphone capture via sounddevice + numpy with live input device probing &
  multi-host-API fallback (Default -> WASAPI shared -> DirectSound -> MME -> Windows WDM-KS).
- User-selectable microphone input device (`list_input_devices`, `set_input_device`).
- Adaptive noise-floor VAD (calibrated from first ~250ms) + dynamic auto-gain normalization
  for quiet laptop/USB microphones before passing audio to faster-whisper.
- Real-time RMS/Peak diagnostics + 24-band FFT spectrum for the 3D crystal ring & dock meter.
- Click-to-submit during Recording, Hold push-to-talk (PTT), wake word ("Hey Mitra"),
  and a background no-audio safety watchdog so Listening... can never hang.
"""
from __future__ import annotations

import asyncio
import collections
import os
import re
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Any, Callable

from . import automation

WAKE_RE = re.compile(r"(?:^|[\s,.!?])(?:(?:hey|hi|ok|okay)\s+)?mith?raa?(?:[\s,.!?]+|$)", re.IGNORECASE)
STOP_RE = re.compile(r"\b(?:stop\s+mitra|cancel\s+mitra|mitra\s+aapu|stop\s+listening)\b", re.IGNORECASE)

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


def _check_windows_mic_privacy() -> str | None:
    """Return 'allow' / 'deny' / None for Windows desktop-app microphone consent."""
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
    """Pick the best already-cached faster-whisper model when 'auto' is selected."""
    if preferred and preferred != "auto":
        return preferred
    cache = Path.home() / ".cache" / "huggingface" / "hub"
    is_telugu = (language or "").lower().startswith("te")
    order = (
        ["small", "base", "tiny", "large-v3-turbo", "small.en", "base.en"]
        if is_telugu
        else ["base.en", "small.en", "base", "tiny", "small", "large-v3-turbo"]
    )
    if cache.exists():
        names = {p.name.lower() for p in cache.glob("models--*")}
        for cand in order:
            token = f"faster-whisper-{cand.lower()}"
            if any(token in n for n in names):
                return cand
    return "tiny"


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
    # Remove any tiny DC offset before scaling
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

        # Public state
        self.wake_enabled = False
        self.listening_command = False
        self.ptt_active = False
        self.speaking = False
        self.phase = "off"  # off | loading | wakeListening | wakeDetected | recording | processing | speaking | error
        self.permission = "prompt"  # prompt | granted | denied
        self.preferred_device = "auto"  # "auto" or stringified sounddevice input index
        self.model_size = "auto"  # auto | tiny | base | base.en | small | small.en | large-v3-turbo
        self.active_model_name = ""
        self.language = "auto"
        self.tts_backend = "sapi"  # sapi | edge
        self.live_text = ""
        self.last_transcript = ""
        self.error = ""
        self.notice = ""
        self.level = 0.0
        self.raw_rms = 0.0
        self.peak = 0.0
        self.noise_floor = 0.0
        self.vad_threshold = MIN_VAD_THRESHOLD
        self.levels: list[float] = [0.0] * BANDS
        self.device_label = "Default Microphone"
        self.engine_label = "faster-whisper (native offline)"
        self.spoken = True

        self._lock = threading.RLock()
        self._whisper_model: Any = None
        self._stt_backend = "whisper"  # whisper | speech_recognition | sapi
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
        self._watchdog_active = False

    # Compatibility properties
    @property
    def enabled(self) -> bool:
        return self.wake_enabled or self.listening_command or self.ptt_active

    @property
    def issue(self) -> str:
        return self.error

    @issue.setter
    def issue(self, val: str) -> None:
        self.error = val

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            live = self._stream is not None and (self.wake_enabled or self.listening_command or self.ptt_active)
            return {
                "enabled": self.wake_enabled,
                "wakeEnabled": self.wake_enabled,
                "micLive": live,
                "live": live,
                "phase": self.phase,
                "permission": self.permission,
                "speaking": self.speaking,
                "spoken": self.spoken,
                "selectedDevice": self.preferred_device,
                "modelSize": self.model_size,
                "activeModel": self.active_model_name,
                "language": self.language,
                "ttsBackend": self.tts_backend,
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
                "sttBackend": self._stt_backend,
            }

    def list_input_devices(self) -> list[dict[str, Any]]:
        """List selectable Windows microphone input devices."""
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
                low = name.lower()
                # Skip noisy disconnected Bluetooth Hands-Free entries unless explicitly selected
                if "bthhfenum" in low and str(i) != self.preferred_device:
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
        """Switch preferred microphone input device and reopen stream if currently active."""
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

    def _ensure_stt(self) -> str:
        """Load faster-whisper lazily; fall back gracefully to SpeechRecognition or Windows SAPI."""
        if self._whisper_model is not None:
            self._stt_backend = "whisper"
            return "whisper"
        with self._model_lock:
            if self._whisper_model is not None:
                self._stt_backend = "whisper"
                return "whisper"
            try:
                from faster_whisper import WhisperModel

                chosen = _cached_whisper_model(self.model_size, self.language)
                self._whisper_model = WhisperModel(chosen, device="cpu", compute_type="int8")
                self.active_model_name = chosen
                self._stt_backend = "whisper"
                self.engine_label = f"faster-whisper ({chosen}, offline CPU)"
                return "whisper"
            except Exception as exc:
                self.active_model_name = ""
                try:
                    import speech_recognition  # noqa: F401

                    self._stt_backend = "speech_recognition"
                    self.engine_label = "SpeechRecognition (fallback)"
                    return "speech_recognition"
                except Exception:
                    if os.name == "nt":
                        self._stt_backend = "sapi"
                        self.engine_label = "Windows System.Speech (fallback)"
                        return "sapi"
                    raise RuntimeError(f"Speech-to-text unavailable: {exc}") from exc

    def _open_input_stream(self) -> tuple[Any, int, str]:
        """Probe and open a live Windows input stream delivering non-zero audio frames."""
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
            raise RuntimeError(
                "Microphone access is disabled in Windows Settings → Privacy & security → Microphone."
            )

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

        # 0. Explicit user-selected device first
        explicit = False
        if self.preferred_device != "auto" and self.preferred_device.isdigit():
            sel = int(self.preferred_device)
            if 0 <= sel < len(devices) and int(devices[sel].get("max_input_channels", 0)) > 0:
                explicit = True
                add_device(sel, devices[sel], prefer_16k=False)

        # 1. Default input index directly
        if isinstance(default_in_idx, int) and 0 <= default_in_idx < len(devices):
            add_device(default_in_idx, devices[default_in_idx], prefer_16k=True)

        # 2. Same physical device name across other Windows host APIs (WASAPI, DirectSound, MME, WDM-KS)
        if default_name:
            name_low = default_name.lower()
            for i, d in inputs:
                if i == default_in_idx:
                    continue
                dn = str(d.get("name", "")).lower()
                if dn == name_low or (default_stem and len(default_stem) >= 4 and default_stem in dn):
                    add_device(i, d, prefer_16k=False)

        # 3. Other real hardware microphones (prefer Array / physical mics; skip virtual Voicemeeter / BT HF)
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
        fallback_stream: tuple[Any, int, str, float] | None = None
        failed_dev_ids: set[int] = set()

        for dev_idx, sr, ch, extra, label in candidates:
            if dev_idx in failed_dev_ids and explicit is False and "WDM-KS" not in label:
                pass
            try:
                # Quick live probe when auto-selecting so we skip silent/zero-callback devices
                if explicit and dev_idx == int(self.preferred_device):
                    stream = sd.InputStream(
                        device=dev_idx,
                        samplerate=sr,
                        channels=ch,
                        dtype="float32",
                        blocksize=0,
                        extra_settings=extra,
                        callback=self._audio_callback,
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
                    device=dev_idx,
                    samplerate=sr,
                    channels=ch,
                    dtype="float32",
                    blocksize=0,
                    extra_settings=extra,
                    callback=_probe_cb,
                )
                pst.start()
                time.sleep(0.28)
                pst.stop()
                pst.close()

                peak_val = max(probe_peaks) if probe_peaks else 0.0
                if probe_frames["n"] > 0 and peak_val >= 0.0002:
                    stream = sd.InputStream(
                        device=dev_idx,
                        samplerate=sr,
                        channels=ch,
                        dtype="float32",
                        blocksize=0,
                        extra_settings=extra,
                        callback=self._audio_callback,
                    )
                    stream.start()
                    self.permission = "granted"
                    return stream, sr, label

                if probe_frames["n"] > 0 and (fallback_stream is None or peak_val > fallback_stream[3]):
                    fallback_stream = (dev_idx, sr, ch, peak_val, extra, label)  # type: ignore[assignment]
            except Exception as exc:
                last_err = exc
                failed_dev_ids.add(dev_idx)
                continue

        if fallback_stream is not None:
            dev_idx, sr, ch, _pk, extra, label = fallback_stream  # type: ignore[misc]
            stream = sd.InputStream(
                device=dev_idx,
                samplerate=sr,
                channels=ch,
                dtype="float32",
                blocksize=0,
                extra_settings=extra,
                callback=self._audio_callback,
            )
            stream.start()
            self.permission = "granted"
            return stream, sr, label

        if _check_windows_mic_privacy() == "deny":
            self.permission = "denied"
            raise RuntimeError(
                "Microphone access is disabled in Windows Settings → Privacy & security → Microphone."
            )
        detail = str(last_err) if last_err else "No compatible audio stream found."
        raise RuntimeError(
            f"Could not open microphone ({detail}). Select another microphone in Settings → Voice."
        )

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
                    if self.phase != "recording":
                        continue
                    elapsed = time.monotonic() - self._listen_started_at
                    if elapsed >= NO_SPEECH_TIMEOUT_SECONDS and (not self._in_speech or self._session_peak < SILENT_PEAK_EPS):
                        self.listening_command = False
                        self.notice = NO_AUDIO_MESSAGE
                        self.error = NO_AUDIO_MESSAGE
                        self.live_text = ""
                        self.phase = "error" if not self.wake_enabled else "wakeListening"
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
        """Single-turn click-to-talk with adaptive VAD and no-audio safety timeout."""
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
            need_boot = self._stream is None or (self._whisper_model is None and self._stt_backend == "whisper")
            if need_boot:
                self.phase = "loading"
                self.live_text = "Starting microphone…"
            else:
                self.phase = "recording"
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
                        self.phase = "recording"
                        self.live_text = "Loading local speech model…" if self._whisper_model is None else ""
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
                        self.phase = "error"
                    self._emit_state()

            threading.Thread(target=boot, daemon=True).start()
        else:
            self._start_watchdog(sid)
        return self.snapshot()

    def stop_listening(self, submit_if_captured: bool = False) -> dict[str, Any]:
        """Stop active listening; when click-to-submit is true, transcribe captured audio immediately."""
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
                self.phase = "wakeListening" if self.wake_enabled and self._stream is not None else "error"
            if not self.wake_enabled:
                self._close_stream()
            self._emit_state()
            return self.snapshot()

        with self._lock:
            if self.wake_enabled and self._stream is not None:
                self.phase = "wakeListening"
            else:
                self.phase = "off"
        if not self.wake_enabled:
            self._close_stream()
        self._emit_state()
        return self.snapshot()

    def start_ptt(self) -> dict[str, Any]:
        """Begin Hold push-to-talk capture (records continuously until stop_ptt)."""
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
            self.phase = "loading" if need_stream else "recording"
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
                        self.phase = "recording"
                    self._emit_state()
                    self._ensure_stt()
                except Exception as exc:
                    with self._lock:
                        self.ptt_active = False
                        self.error = str(exc)
                        self.notice = str(exc)
                        self.phase = "error"
                    self._emit_state()

            threading.Thread(target=boot, daemon=True).start()
        elif self._whisper_model is None:
            threading.Thread(target=self._safe_ensure_stt, daemon=True).start()
        return self.snapshot()

    def stop_ptt(self) -> dict[str, Any]:
        """Release Hold push-to-talk and transcribe everything captured."""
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
                self.phase = "wakeListening" if self.wake_enabled and self._stream is not None else ("error" if chunks else "off")
                self.live_text = ""
            if not self.wake_enabled:
                self._close_stream()
            self._emit_state()
        return self.snapshot()

    def set_wake_enabled(self, enabled: bool) -> dict[str, Any]:
        """Enable or disable background 'Hey Mitra' / 'Mitra' wake listening."""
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
                self.phase = "off"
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
            need_boot = self._stream is None or (self._whisper_model is None and self._stt_backend == "whisper")
            self.phase = "loading" if need_boot else "wakeListening"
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
                            self.phase = "wakeListening"
                    self._emit_state()
                    self._ensure_stt()
                except Exception as exc:
                    with self._lock:
                        self.wake_enabled = False
                        self.error = str(exc)
                        self.notice = str(exc)
                        self.phase = "error"
                    self._emit_state()

            threading.Thread(target=boot, daemon=True).start()
        return self.snapshot()

    # Backward-compatible aliases
    def start(self) -> None:
        self.set_wake_enabled(True)

    def stop(self) -> None:
        self.set_wake_enabled(False)

    def trigger_manual(self) -> None:
        self.start_listening()

    def _safe_ensure_stt(self) -> None:
        try:
            self._ensure_stt()
        except Exception as exc:
            with self._lock:
                self.error = str(exc)
                self.phase = "error"
            self._emit_state()

    # --- Audio Callback ---
    def _audio_callback(self, indata: Any, _frames: int, _time_info: Any, _status: Any) -> None:
        if self._paused_for_tts:
            return
        if not (self.wake_enabled or self.listening_command or self.ptt_active):
            return
        import numpy as np

        mono = indata[:, 0] if indata.ndim == 2 and indata.shape[1] == 1 else np.mean(indata, axis=1)
        chunk_16k = _resample_to_16k(mono, self._input_rate, np)
        dur = chunk_16k.size / float(TARGET_RATE)

        rms = float(np.sqrt(np.mean(chunk_16k * chunk_16k) + 1e-12))
        pk = float(np.max(np.abs(chunk_16k)))

        flush_chunks: list[Any] | None = None
        flush_is_cmd = False

        with self._lock:
            self.raw_rms = rms
            self.peak = pk
            if pk > self._session_peak:
                self._session_peak = pk

            # Adaptive noise-floor calibration from the first ~250ms of each session
            if self._calibrating:
                self._calib_samples.append(rms)
                self._calib_seconds += dur
                if self._calib_seconds >= CALIBRATION_SECONDS:
                    sorted_s = sorted(self._calib_samples)
                    median_noise = sorted_s[len(sorted_s) // 2] if sorted_s else 0.0
                    self.noise_floor = median_noise
                    self.vad_threshold = max(MIN_VAD_THRESHOLD, median_noise * 2.8)
                    self._calibrating = False

            # Dynamic meter gain so quiet USB/laptop mics still animate crisply
            meter_gain = min(90.0, max(20.0, 0.42 / max(self.vad_threshold, 0.004)))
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
                thresh = self.vad_threshold
                if not self._calibrating and rms > thresh:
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

    # --- Transcription ---
    def _dispatch_transcription(self, chunks: list[Any], is_command: bool) -> None:
        if self._transcribe_busy:
            return
        total_samples = sum(c.size for c in chunks)
        if total_samples < int(TARGET_RATE * 0.22):
            with self._lock:
                self.phase = "wakeListening" if self.wake_enabled else "off"
            if not self.wake_enabled:
                self._close_stream()
            self._emit_state()
            return

        with self._lock:
            self._transcribe_busy = True
            if is_command:
                self.phase = "processing"
                self.live_text = "Transcribing…"
        if is_command:
            self._emit_state()

        def work() -> None:
            try:
                import numpy as np

                backend = self._ensure_stt()
                audio = np.concatenate(chunks, axis=0).astype(np.float32)
                audio = normalize_audio_for_stt(audio, np)
                text = self._transcribe_audio(audio, backend, np)
                self._handle_transcript(text, is_command)
            except Exception as exc:
                with self._lock:
                    self.error = str(exc)
                    self.live_text = ""
                    self.phase = "error" if is_command else ("wakeListening" if self.wake_enabled else "off")
                self._emit_state()
            finally:
                with self._lock:
                    self._transcribe_busy = False
                if not self.wake_enabled and not self.listening_command and not self.ptt_active and not self.speaking:
                    self._close_stream()
                    with self._lock:
                        if self.phase not in ("error",):
                            self.phase = "off"
                    self._emit_state()

        threading.Thread(target=work, daemon=True).start()

    def _transcribe_audio(self, audio: Any, backend: str, np: Any) -> str:
        if backend == "whisper" and self._whisper_model is not None:
            lang_opt = None
            if self.language and self.language != "auto":
                if self.active_model_name.endswith(".en"):
                    lang_opt = "en"
                else:
                    lang_opt = self.language.split("-")[0]
            segments, _ = self._whisper_model.transcribe(
                audio,
                language=lang_opt,
                beam_size=1,
                vad_filter=True,
                initial_prompt="MITRA commands: open Notepad, open WhatsApp in Chrome, open YouTube in Edge, Downloads, VS Code, volume.",
            )
            return " ".join(seg.text.strip() for seg in segments).strip()

        pcm16 = (np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = Path(tf.name)
        try:
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(TARGET_RATE)
                wf.writeframes(pcm16.tobytes())

            if backend == "speech_recognition":
                import speech_recognition as sr

                rec = sr.Recognizer()
                with sr.AudioFile(str(wav_path)) as src:
                    data = rec.record(src)
                return str(rec.recognize_google(data, language="en-IN")).strip()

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

    def _handle_transcript(self, text: str, is_command: bool) -> None:
        cleaned = (text or "").strip()
        if cleaned.lower().strip(".!?, ") in ("", "you", "thank you", "thanks for watching", "subtitle", "subtitles"):
            with self._lock:
                self.live_text = ""
                if is_command:
                    self.phase = "wakeListening" if self.wake_enabled else "off"
            self._emit_state()
            return

        with self._lock:
            self.last_transcript = cleaned
            self.live_text = ""
            self.notice = ""
            self.error = ""

        if STOP_RE.search(cleaned):
            with self._lock:
                self.listening_command = False
                self._follow_until = 0.0
                self.phase = "wakeListening" if self.wake_enabled else "off"
            self.on_stop()
            self._emit_state()
            return

        if is_command or time.time() < self._follow_until:
            with self._lock:
                self.listening_command = False
                self.phase = "wakeListening" if self.wake_enabled else "off"
            self.on_command(cleaned)
            self._emit_state()
            return

        if WAKE_RE.search(cleaned):
            with self._lock:
                self.phase = "wakeDetected"
            self.on_wake()
            self._emit_state()
            after = WAKE_RE.sub("", cleaned).strip(" ,.!?")
            if after:
                with self._lock:
                    self.phase = "wakeListening" if self.wake_enabled else "off"
                self.on_command(after)
            else:
                with self._lock:
                    self.listening_command = True
                    self._listen_started_at = time.monotonic()
                    self._follow_until = time.time() + FOLLOW_UP_SECONDS
                    self.phase = "recording"
                self._start_watchdog(self._session_id)
            self._emit_state()

    # --- Echo-Safe Native TTS ---
    def speak(self, text: str, voice_name: str = "") -> None:
        if not self.spoken or not (text or "").strip():
            return

        def worker() -> None:
            with self._lock:
                self.speaking = True
                self._paused_for_tts = True
                self._reset_buffers()
                prev_phase = self.phase
                self.phase = "speaking"
            self._emit_state()
            try:
                if self.tts_backend == "edge":
                    try:
                        self._speak_edge(text, voice_name or "en-IN-NeerjaNeural")
                        return
                    except Exception:
                        pass
                automation.speak_sapi(text, voice_name=voice_name, rate=0)
                time.sleep(min(8.0, max(1.1, len(text) * 0.055)))
            finally:
                time.sleep(0.25)
                with self._lock:
                    self.speaking = False
                    self._paused_for_tts = False
                    if self.wake_enabled:
                        self.phase = "wakeListening"
                    elif self.listening_command or self.ptt_active:
                        self.phase = "recording"
                    elif prev_phase == "error":
                        self.phase = "error"
                    else:
                        self.phase = "off"
                self._emit_state()

        threading.Thread(target=worker, daemon=True).start()

    @staticmethod
    def _speak_edge(text: str, voice: str) -> None:
        import edge_tts

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
            mp3_path = Path(tf.name)
        try:
            async def _gen() -> None:
                comm = edge_tts.Communicate(text, voice)
                await comm.save(str(mp3_path))

            asyncio.run(_gen())
            ps = (
                "Add-Type -AssemblyName presentationCore; "
                "$p = New-Object System.Windows.Media.MediaPlayer; "
                f"$p.Open([Uri]'{automation.ps_quote(mp3_path)}'); "
                "$p.Play(); Start-Sleep -Milliseconds 300; "
                "while ($p.NaturalDuration.HasTimeSpan -eq $false) { Start-Sleep -Milliseconds 100 }; "
                "$ms = [int]$p.NaturalDuration.TimeSpan.TotalMilliseconds; "
                "Start-Sleep -Milliseconds ($ms + 200); $p.Close()"
            )
            automation._run_ps(ps, timeout=45)
        finally:
            mp3_path.unlink(missing_ok=True)
