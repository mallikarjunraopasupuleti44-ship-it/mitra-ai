"""MITRA 7 Connected Applications, Contact Mappings & Idempotency Manager.

Security guarantees:
- Passwords, OAuth tokens, and API keys are NEVER written to SQLite or plaintext logs.
  All credentials live exclusively in Windows Credential Manager via `keyring`
  (service prefix `MITRA7-Connector-<id>`).
- SQLite stores ONLY non-sensitive metadata: connection status, granted scopes/permissions,
  account label, contact display-name -> phone/email mappings, operation history, and
  message idempotency digests to prevent duplicate sends during retries.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import datetime, timezone
from typing import Any

from .core import MitraProblem, clean, words
from .security_engine import redact_secrets
from .store import Store

_KEYRING_PREFIX = "MITRA7-Connector-"

SUPPORTED_APPS: dict[str, dict[str, Any]] = {
    "whatsapp": {
        "name": "WhatsApp",
        "kind": "messaging",
        "authType": "meta_business_token",
        "officialApiNote": "Official WhatsApp Business Cloud API supported. No official personal-account API exists.",
        "capabilities": ["send_template_or_text_api", "verify_service_acceptance", "contact_resolution"],
        "requiredFields": ["phone_number_id", "access_token"],
    },
    "gmail": {
        "name": "Gmail",
        "kind": "email",
        "authType": "google_oauth2",
        "officialApiNote": "Official Google Gmail REST API (OAuth 2.0).",
        "capabilities": ["search_emails", "read_email", "create_draft", "send_email", "download_attachment"],
        "requiredFields": ["access_token"],
    },
    "outlook": {
        "name": "Outlook",
        "kind": "email",
        "authType": "microsoft_graph_oauth2",
        "officialApiNote": "Official Microsoft Graph Mail API (MSAL / OAuth 2.0).",
        "capabilities": ["search_emails", "read_email", "create_draft", "send_email", "download_attachment"],
        "requiredFields": ["access_token"],
    },
    "calendar": {
        "name": "Google Calendar",
        "kind": "calendar",
        "authType": "google_oauth2",
        "officialApiNote": "Official Google Calendar API v3.",
        "capabilities": ["list_events", "create_event"],
        "requiredFields": ["access_token"],
    },
    "gdrive": {
        "name": "Google Drive",
        "kind": "storage",
        "authType": "google_oauth2",
        "officialApiNote": "Official Google Drive API v3 (metadata/read adapter planned; connect token to enable).",
        "capabilities": ["status_only"],
        "requiredFields": ["access_token"],
    },
    "onedrive": {
        "name": "Microsoft OneDrive",
        "kind": "storage",
        "authType": "microsoft_graph_oauth2",
        "officialApiNote": "Official Microsoft Graph Drive API (metadata/read adapter planned; connect token to enable).",
        "capabilities": ["status_only"],
        "requiredFields": ["access_token"],
    },
    "telegram": {
        "name": "Telegram",
        "kind": "messaging",
        "authType": "bot_token",
        "officialApiNote": "Official Telegram Bot API (bot-to-user messaging only; no personal-account API).",
        "capabilities": ["bot_send_message"],
        "requiredFields": ["bot_token", "default_chat_id"],
    },
    "github": {
        "name": "GitHub",
        "kind": "developer",
        "authType": "personal_access_token",
        "officialApiNote": "Official GitHub REST API v3.",
        "capabilities": ["list_repos", "list_issues", "create_issue"],
        "requiredFields": ["access_token"],
    },
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _keyring_available() -> bool:
    try:
        import keyring  # noqa: F401

        return True
    except Exception:
        return False


class ConnectionManager:
    def __init__(self, store: Store) -> None:
        self.store = store
        self._lock = threading.RLock()
        self._init_schema()

    def _init_schema(self) -> None:
        with self.store._lock:
            self.store._conn.execute(
                "CREATE TABLE IF NOT EXISTS connections("
                "app_id TEXT PRIMARY KEY, "
                "status TEXT NOT NULL DEFAULT 'disconnected', "
                "account_label TEXT NOT NULL DEFAULT '', "
                "metadata_json TEXT NOT NULL DEFAULT '{}', "
                "permissions_json TEXT NOT NULL DEFAULT '[]', "
                "updated_at TEXT NOT NULL)"
            )
            self.store._conn.execute(
                "CREATE TABLE IF NOT EXISTS connector_ops("
                "id INTEGER PRIMARY KEY, "
                "app_id TEXT NOT NULL, "
                "operation TEXT NOT NULL, "
                "status TEXT NOT NULL, "
                "detail TEXT NOT NULL, "
                "created_at TEXT NOT NULL)"
            )
            self.store._conn.execute(
                "CREATE TABLE IF NOT EXISTS contact_mappings("
                "id INTEGER PRIMARY KEY, "
                "app_id TEXT NOT NULL, "
                "display_name TEXT NOT NULL, "
                "address TEXT NOT NULL, "
                "note TEXT NOT NULL DEFAULT '', "
                "created_at TEXT NOT NULL)"
            )
            self.store._conn.execute(
                "CREATE TABLE IF NOT EXISTS idempotency_keys("
                "idem_key TEXT PRIMARY KEY, "
                "app_id TEXT NOT NULL, "
                "status TEXT NOT NULL, "
                "external_id TEXT NOT NULL DEFAULT '', "
                "created_at REAL NOT NULL)"
            )
            self.store._conn.commit()

    def _set_secret(self, app_id: str, secret_payload: dict[str, str]) -> bool:
        if not secret_payload:
            return False
        if not _keyring_available():
            raise MitraProblem("Windows Credential Manager (keyring) is unavailable; refusing plaintext secret storage.")
        import keyring

        keyring.set_password(f"{_KEYRING_PREFIX}{app_id}", "credentials", json.dumps(secret_payload))
        return True

    def get_credentials(self, app_id: str) -> dict[str, str]:
        if not _keyring_available():
            return {}
        try:
            import keyring

            raw = keyring.get_password(f"{_KEYRING_PREFIX}{app_id}", "credentials")
            return json.loads(raw) if raw else {}
        except Exception:
            return {}

    def _delete_secret(self, app_id: str) -> None:
        if not _keyring_available():
            return
        try:
            import keyring

            keyring.delete_password(f"{_KEYRING_PREFIX}{app_id}", "credentials")
        except Exception:
            pass

    def connect(
        self,
        app_id: str,
        account_label: str,
        secrets_dict: dict[str, str] | None = None,
        metadata: dict[str, str] | None = None,
        permissions: list[str] | None = None,
    ) -> dict[str, Any]:
        aid = (app_id or "").strip().lower()
        if aid not in SUPPORTED_APPS:
            raise MitraProblem(f"Unsupported connector: {app_id}")
        if secrets_dict:
            self._set_secret(aid, {k: str(v).strip() for k, v in secrets_dict.items() if str(v).strip()})
        safe_meta = {k: str(v)[:160] for k, v in (metadata or {}).items() if "token" not in k.lower() and "secret" not in k.lower() and "password" not in k.lower()}
        perms = [clean(p)[:60] for p in (permissions or SUPPORTED_APPS[aid]["capabilities"])]
        with self.store._lock:
            self.store._conn.execute(
                "INSERT INTO connections(app_id, status, account_label, metadata_json, permissions_json, updated_at) "
                "VALUES(?, 'connected', ?, ?, ?, ?) "
                "ON CONFLICT(app_id) DO UPDATE SET status='connected', account_label=excluded.account_label, "
                "metadata_json=excluded.metadata_json, permissions_json=excluded.permissions_json, updated_at=excluded.updated_at",
                (aid, redact_secrets(clean(account_label)[:100]), json.dumps(safe_meta), json.dumps(perms), _now_iso()),
            )
            self.store._conn.commit()
        self.log_operation(aid, "connect", "ok", f"Connected account '{redact_secrets(account_label)}'")
        return self.get_connection(aid)

    def disconnect(self, app_id: str, delete_credentials: bool = True) -> dict[str, Any]:
        aid = (app_id or "").strip().lower()
        if aid not in SUPPORTED_APPS:
            raise MitraProblem(f"Unsupported connector: {app_id}")
        if delete_credentials:
            self._delete_secret(aid)
        with self.store._lock:
            self.store._conn.execute(
                "INSERT INTO connections(app_id, status, account_label, metadata_json, permissions_json, updated_at) "
                "VALUES(?, 'disconnected', '', '{}', '[]', ?) "
                "ON CONFLICT(app_id) DO UPDATE SET status='disconnected', updated_at=excluded.updated_at",
                (aid, _now_iso()),
            )
            self.store._conn.commit()
        self.log_operation(aid, "revoke" if delete_credentials else "disconnect", "ok", "Credentials removed" if delete_credentials else "Disconnected")
        return self.get_connection(aid)

    def get_connection(self, app_id: str) -> dict[str, Any]:
        aid = (app_id or "").strip().lower()
        spec = SUPPORTED_APPS.get(aid)
        if not spec:
            raise MitraProblem(f"Unsupported connector: {app_id}")
        with self.store._lock:
            row = self.store._conn.execute(
                "SELECT status, account_label, metadata_json, permissions_json, updated_at FROM connections WHERE app_id=?",
                (aid,),
            ).fetchone()
        status = row["status"] if row else "disconnected"
        has_creds = bool(self.get_credentials(aid))
        return {
            "id": aid,
            "name": spec["name"],
            "kind": spec["kind"],
            "authType": spec["authType"],
            "officialApiNote": spec["officialApiNote"],
            "capabilities": list(spec["capabilities"]),
            "requiredFields": list(spec["requiredFields"]),
            "status": status if (status == "connected" and has_creds) else ("configured_no_secret" if status == "connected" else "disconnected"),
            "connected": status == "connected" and has_creds,
            "accountLabel": row["account_label"] if row else "",
            "metadata": json.loads(row["metadata_json"]) if row else {},
            "permissions": json.loads(row["permissions_json"]) if row else [],
            "updatedAt": row["updated_at"] if row else "",
            "hasStoredCredentials": has_creds,
            "keyringAvailable": _keyring_available(),
        }

    def list_connections(self) -> list[dict[str, Any]]:
        return [self.get_connection(aid) for aid in SUPPORTED_APPS]

    def log_operation(self, app_id: str, operation: str, status: str, detail: str) -> None:
        with self.store._lock:
            self.store._conn.execute(
                "INSERT INTO connector_ops(app_id, operation, status, detail, created_at) VALUES(?, ?, ?, ?, ?)",
                (app_id, clean(operation)[:60], clean(status)[:30], redact_secrets(detail)[:300], _now_iso()),
            )
            self.store._conn.execute(
                "DELETE FROM connector_ops WHERE id NOT IN (SELECT id FROM connector_ops ORDER BY id DESC LIMIT 200)"
            )
            self.store._conn.commit()

    def recent_operations(self, app_id: str | None = None, limit: int = 25) -> list[dict[str, Any]]:
        with self.store._lock:
            if app_id:
                rows = self.store._conn.execute(
                    "SELECT id, app_id, operation, status, detail, created_at FROM connector_ops WHERE app_id=? ORDER BY id DESC LIMIT ?",
                    (app_id, int(limit)),
                ).fetchall()
            else:
                rows = self.store._conn.execute(
                    "SELECT id, app_id, operation, status, detail, created_at FROM connector_ops ORDER BY id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
        return [
            {
                "id": r["id"],
                "appId": r["app_id"],
                "operation": r["operation"],
                "status": r["status"],
                "detail": r["detail"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    # Contact mappings (supports ambiguity detection for WhatsApp / email)
    def save_contact_mapping(self, app_id: str, display_name: str, address: str, note: str = "") -> dict[str, Any]:
        aid = (app_id or "whatsapp").strip().lower()
        name = clean(display_name)[:80]
        addr = clean(address)[:120]
        if not name or not addr:
            raise MitraProblem("Contact display name and address (phone/email) are required.")
        with self.store._lock:
            cur = self.store._conn.execute(
                "INSERT INTO contact_mappings(app_id, display_name, address, note, created_at) VALUES(?, ?, ?, ?, ?)",
                (aid, name, addr, clean(note)[:80], _now_iso()),
            )
            self.store._conn.commit()
            cid = int(cur.lastrowid)
        return {"id": cid, "appId": aid, "displayName": name, "address": addr, "note": clean(note)[:80]}

    def list_contacts(self, app_id: str | None = None) -> list[dict[str, Any]]:
        with self.store._lock:
            if app_id:
                rows = self.store._conn.execute(
                    "SELECT id, app_id, display_name, address, note, created_at FROM contact_mappings WHERE app_id=? ORDER BY display_name ASC",
                    (app_id.lower(),),
                ).fetchall()
            else:
                rows = self.store._conn.execute(
                    "SELECT id, app_id, display_name, address, note, created_at FROM contact_mappings ORDER BY app_id ASC, display_name ASC"
                ).fetchall()
        return [
            {"id": r["id"], "appId": r["app_id"], "displayName": r["display_name"], "address": r["address"], "note": r["note"]}
            for r in rows
        ]

    def delete_contact(self, contact_id: int) -> bool:
        with self.store._lock:
            cur = self.store._conn.execute("DELETE FROM contact_mappings WHERE id=?", (int(contact_id),))
            self.store._conn.commit()
            return cur.rowcount > 0

    def resolve_contact(self, app_id: str, query_name: str) -> list[dict[str, Any]]:
        """Return all matching approved contacts (len > 1 signals ambiguity -> ask user!)."""
        target = words(query_name)
        if not target:
            return []
        all_c = self.list_contacts(app_id)
        exact = [c for c in all_c if words(c["displayName"]) == target]
        if exact:
            return exact
        return [c for c in all_c if target in words(c["displayName"]) or words(c["displayName"]) in target]

    # Message idempotency guard (prevents duplicate sends on retry)
    @staticmethod
    def make_idempotency_key(app_id: str, recipient: str, message: str, bucket_seconds: int = 300) -> str:
        bucket = int(time.time() // max(10, bucket_seconds))
        raw = f"{app_id}|{recipient.strip().lower()}|{message.strip()}|{bucket}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]

    def check_idempotency(self, idem_key: str) -> dict[str, Any] | None:
        with self.store._lock:
            row = self.store._conn.execute(
                "SELECT status, external_id, created_at FROM idempotency_keys WHERE idem_key=?",
                (idem_key,),
            ).fetchone()
        if not row:
            return None
        return {"status": row["status"], "externalId": row["external_id"], "createdAt": row["created_at"]}

    def record_idempotency(self, idem_key: str, app_id: str, status: str, external_id: str = "") -> None:
        with self.store._lock:
            self.store._conn.execute(
                "INSERT INTO idempotency_keys(idem_key, app_id, status, external_id, created_at) VALUES(?, ?, ?, ?, ?) "
                "ON CONFLICT(idem_key) DO UPDATE SET status=excluded.status, external_id=excluded.external_id",
                (idem_key, app_id, status, external_id, time.time()),
            )
            self.store._conn.commit()
