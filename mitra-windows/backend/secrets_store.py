"""Secure API key and sensitive-byte storage for MITRA 7 on Windows.

- Optional cloud API keys (Gemini, OpenAI) are NEVER stored in SQLite or plain text files.
- Uses Windows Credential Manager (`keyring`) with service `MITRA7-Windows` and reads legacy
  `MITRA6-Windows` transparently for upgrade continuity.
- Provides Windows DPAPI helpers (`protect_local_bytes` / `unprotect_local_bytes`) for local
  sensitive blobs (note: the general SQLite DB itself is NOT encrypted; do not claim otherwise).
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os

SERVICE_NAME = "MITRA7-Windows"
LEGACY_SERVICE_NAME = "MITRA6-Windows"
SUPPORTED_PROVIDERS = ("gemini", "openai")


def _keyring():
    try:
        import keyring

        return keyring
    except Exception:
        return None


def is_available() -> bool:
    return _keyring() is not None


def set_api_key(provider: str, api_key: str) -> bool:
    prov = (provider or "").strip().lower()
    if prov not in SUPPORTED_PROVIDERS:
        raise ValueError(f"Unsupported provider: {prov}")
    kr = _keyring()
    if kr is None:
        raise RuntimeError("Windows Credential Manager backend (keyring) is unavailable.")
    val = (api_key or "").strip()
    if not val:
        delete_api_key(prov)
        return False
    kr.set_password(SERVICE_NAME, f"{prov}_api_key", val)
    return True


def get_api_key(provider: str) -> str | None:
    prov = (provider or "").strip().lower()
    if prov not in SUPPORTED_PROVIDERS:
        return None
    kr = _keyring()
    if kr is None:
        return None
    for svc in (SERVICE_NAME, LEGACY_SERVICE_NAME):
        try:
            val = kr.get_password(svc, f"{prov}_api_key")
            if val:
                return val
        except Exception:
            continue
    return None


def has_api_key(provider: str) -> bool:
    return bool(get_api_key(provider))


def delete_api_key(provider: str) -> None:
    prov = (provider or "").strip().lower()
    kr = _keyring()
    if kr is None:
        return
    for svc in (SERVICE_NAME, LEGACY_SERVICE_NAME):
        try:
            kr.delete_password(svc, f"{prov}_api_key")
        except Exception:
            pass


def status_snapshot() -> dict[str, bool]:
    return {
        "available": is_available(),
        "gemini": has_api_key("gemini"),
        "openai": has_api_key("openai"),
        "dpapiAvailable": os.name == "nt",
    }


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def protect_local_bytes(data: bytes) -> bytes:
    """Encrypt bytes with Windows DPAPI (current-user scope)."""
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI is only available on Windows.")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    in_blob = _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DATA_BLOB()
    if not crypt32.CryptProtectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        raise RuntimeError("DPAPI CryptProtectData failed.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def unprotect_local_bytes(blob: bytes) -> bytes:
    """Decrypt bytes protected with Windows DPAPI (current-user scope)."""
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI is only available on Windows.")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(blob, len(blob))
    in_blob = _DATA_BLOB(len(blob), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        raise RuntimeError("DPAPI CryptUnprotectData failed.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)
