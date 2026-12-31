"""MITRA 7 System Doctor — diagnoses dependencies, models, audio, display, DB & security status."""
from __future__ import annotations

import argparse
import importlib.metadata as md
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import automation, computer_controller, ollama_client, secrets_store  # noqa: E402
from backend.model_manager import ModelManager  # noqa: E402
from backend.performance_manager import PerformanceManager  # noqa: E402
from backend.screen_awareness import ScreenAwarenessEngine  # noqa: E402
from backend.speech_backends import TTSManager, cached_whisper_models  # noqa: E402
from backend.store import Store  # noqa: E402
from backend.wake_word import WakeWordDetector  # noqa: E402


def _check_pip() -> dict[str, Any]:
    try:
        res = subprocess.run([sys.executable, "-m", "pip", "check"], capture_output=True, text=True, timeout=20)
        return {"ok": res.returncode == 0, "output": (res.stdout + res.stderr).strip()}
    except Exception as exc:
        return {"ok": False, "output": str(exc)}


def _pkg_versions() -> dict[str, str]:
    targets = [
        "pywebview", "pystray", "pillow", "psutil", "pywin32", "pywinauto", "comtypes",
        "keyring", "cryptography", "requests", "httpx", "pydantic", "python-dotenv",
        "platformdirs", "pyautogui", "pyperclip", "pycaw", "screen-brightness-control",
        "send2trash", "mss", "playwright", "faster-whisper", "sounddevice", "numpy",
        "pyinstaller", "pytest", "sentence-transformers", "openwakeword", "kokoro",
    ]
    out: dict[str, str] = {}
    for pkg in targets:
        try:
            out[pkg] = md.version(pkg)
        except md.PackageNotFoundError:
            out[pkg] = "absent"
    return out


def diagnose() -> dict[str, Any]:
    perf = PerformanceManager()
    hw = perf.detect_hardware(force=True, sync_wmi=True)
    mm = ModelManager(perf)
    ol_health = ollama_client.list_models(timeout=1.5)
    rec = mm.recommend(hw)
    audio = computer_controller.list_audio_endpoints()
    disp = computer_controller.get_display_info()
    net = computer_controller.network_status()
    screen_st = ScreenAwarenessEngine(enabled=False).status()
    tts = TTSManager().available_providers()
    ww = WakeWordDetector().status()
    pip_chk = _check_pip()

    db_dir = Path(os.environ.get("APPDATA", str(Path.home()))) / "Mitra"
    db_file = db_dir / "local.sqlite"
    db_info = {"dir": str(db_dir), "exists": db_file.exists(), "sizeBytes": db_file.stat().st_size if db_file.exists() else 0}
    if db_file.exists():
        try:
            st = Store(db_dir)
            db_info["schemaVersion"] = st.schema_version()
            st.close()
        except Exception as exc:
            db_info["error"] = str(exc)

    warnings: list[str] = []
    if not pip_chk["ok"]:
        warnings.append(f"pip check reported issues: {pip_chk['output']}")
    if not ol_health.get("available"):
        warnings.append("Ollama daemon is not running on 127.0.0.1:11434 (start with `ollama serve` for Level 3/4 local AI).")
    if not audio["microphones"]:
        warnings.append("No microphone input device detected.")
    if not audio["speakers"]:
        warnings.append("No speaker output device detected.")
    if float(hw.get("availableRamGiB", 0)) < 5.0:
        warnings.append(f"Low available RAM ({hw.get('availableRamGiB')} GiB free); keep ECO profile and avoid heavy models.")
    if not screen_st.get("tesseract", {}).get("available"):
        warnings.append("Tesseract OCR binary not installed (Windows.Media.Ocr built-in fallback still works).")
    if not ww.get("customModelLoaded"):
        warnings.append("No custom MITRA OpenWakeWord .onnx model installed; transcript-based wake detector is active.")

    return {
        "python": sys.version,
        "executable": sys.executable,
        "hardware": hw,
        "display": disp,
        "network": net,
        "audio": {"microphonesCount": len(audio["microphones"]), "speakersCount": len(audio["speakers"]), **audio},
        "pipCheck": pip_chk,
        "packages": _pkg_versions(),
        "ollama": {
            "cliPath": shutil.which("ollama") or "",
            "daemonRunning": bool(ol_health.get("available")),
            "runningModels": ol_health.get("models") or [],
            "cachedManifests": mm.detect_cached_manifests(),
            "recommendedTag": rec["recommendedTag"],
        },
        "speech": {
            "cachedWhisperModels": cached_whisper_models(),
            "tts": tts,
            "wakeWord": ww,
        },
        "screen": screen_st,
        "database": db_info,
        "secrets": secrets_store.status_snapshot(),
        "permissions": automation.permissions_snapshot(),
        "warnings": warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="MITRA 7 System Doctor")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    args = parser.parse_args()
    rep = diagnose()
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        return

    print("=== MITRA 7 System Doctor ===")
    hw = rep["hardware"]
    print(f"OS / Python : {hw['os']} | Python {rep['python'].split()[0]}")
    print(f"CPU / GPU   : {hw['cpuName']} ({hw['physicalCores']}C/{hw['logicalCores']}T) | {hw['gpuName']}")
    print(f"RAM / Disk  : {hw['availableRamGiB']} / {hw['totalRamGiB']} GiB RAM free | {hw['diskFreeGiB']} GiB disk free | Profile: {hw['recommendedProfile'].upper()}")
    print(f"Display     : {rep['display']['width']}x{rep['display']['height']} ({rep['display']['monitors']} monitor(s))")
    print(f"Network     : {'ONLINE' if rep['network']['connected'] else 'OFFLINE'} ({rep['network']['localIp'] or 'no LAN IP'})")
    print(f"Audio       : {rep['audio']['microphonesCount']} mic(s), {rep['audio']['speakersCount']} speaker(s)")
    print(f"pip check   : {'OK' if rep['pipCheck']['ok'] else 'ISSUES'}")
    print(f"Ollama      : {'RUNNING' if rep['ollama']['daemonRunning'] else 'STOPPED'} | Cached: {', '.join(rep['ollama']['cachedManifests']) or 'none'} | Rec: {rep['ollama']['recommendedTag']}")
    print(f"Whisper     : {', '.join(rep['speech']['cachedWhisperModels']) or 'none cached'}")
    print(f"Database    : {rep['database']['dir']} (exists={rep['database']['exists']}, schema v{rep['database'].get('schemaVersion', '?')})")
    if rep["warnings"]:
        print("\nWarnings / Recommendations:")
        for w in rep["warnings"]:
            print(f"  - {w}")
    else:
        print("\nAll checks passed cleanly!")


if __name__ == "__main__":
    main()
