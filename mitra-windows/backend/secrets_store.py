"""Secure API key storage backed by Windows Credential Manager (via keyring).

Optional cloud API keys (Gemini, OpenAI) are NEVER stored in SQLite or plain text files.
"""
from __future__ import annotations

SERVICE_NAME = "MITRA6-Windows"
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
    try:
        return kr.get_password(SERVICE_NAME, f"{prov}_api_key") or None
    except Exception:
        return None


def has_api_key(provider: str) -> bool:
    return bool(get_api_key(provider))


def delete_api_key(provider: str) -> None:
    prov = (provider or "").strip().lower()
    kr = _keyring()
    if kr is None:
        return
    try:
        kr.delete_password(SERVICE_NAME, f"{prov}_api_key")
    except Exception:
        pass


def status_snapshot() -> dict[str, bool]:
    return {
        "available": is_available(),
        "gemini": has_api_key("gemini"),
        "openai": has_api_key("openai"),
    }
