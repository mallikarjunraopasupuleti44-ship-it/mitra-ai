"""Official Gmail API background connector (OAuth access token in Windows Credential Manager)."""
from __future__ import annotations

import base64
import json
import urllib.parse
import urllib.request
from email.message import EmailMessage
from typing import Any

from ..connection_manager import ConnectionManager
from ..security_engine import redact_secrets, wrap_untrusted_content
from .base import ConnectorBase, MessageStatus, OperationResult

_GMAIL_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"


class GmailConnector(ConnectorBase):
    app_id = "gmail"

    def __init__(self, connections: ConnectionManager, http_fn: Any = None) -> None:
        super().__init__(connections)
        self._http_fn = http_fn

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 20.0) -> dict[str, Any]:
        token = self.credentials().get("access_token", "").strip()
        if not token:
            raise PermissionError("Gmail account is not connected (add OAuth access token in Settings -> Connected Applications).")
        url = f"{_GMAIL_BASE}{path}"
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        if self._http_fn is not None:
            return self._http_fn(method, url, body, headers, timeout)
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8") if body is not None else None,
            headers=headers,
            method=method,
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def search_emails(self, query: str, max_results: int = 5) -> OperationResult:
        try:
            q = urllib.parse.quote_plus(query or "in:inbox")
            data = self._call("GET", f"/messages?q={q}&maxResults={max(1, min(20, max_results))}")
            ids = [m["id"] for m in (data.get("messages") or []) if m.get("id")]
            self.connections.log_operation(self.app_id, "search_emails", "ok", f"Found {len(ids)} message(s)")
            return OperationResult(True, self.app_id, "search_emails", "ok", f"Found {len(ids)} email(s).", data={"messageIds": ids})
        except PermissionError as exc:
            return OperationResult(False, self.app_id, "search_emails", "not_connected", str(exc))
        except Exception as exc:
            msg = redact_secrets(str(exc))
            self.connections.log_operation(self.app_id, "search_emails", "failed", msg)
            return OperationResult(False, self.app_id, "search_emails", MessageStatus.FAILED.value, msg)

    def read_email(self, message_id: str) -> OperationResult:
        try:
            data = self._call("GET", f"/messages/{urllib.parse.quote(message_id)}?format=metadata&metadataHeaders=From&metadataHeaders=Subject&metadataHeaders=Date")
            hdrs = {h["name"]: h["value"] for h in ((data.get("payload") or {}).get("headers") or []) if h.get("name")}
            snippet = wrap_untrusted_content("gmail", str(data.get("snippet") or ""))
            self.connections.log_operation(self.app_id, "read_email", "ok", f"Read message {message_id[:16]}")
            return OperationResult(
                True, self.app_id, "read_email", "ok",
                f"From: {hdrs.get('From', '')} | Subject: {hdrs.get('Subject', '')}",
                external_id=message_id,
                data={"headers": hdrs, "snippet": snippet, "untrusted": True},
            )
        except PermissionError as exc:
            return OperationResult(False, self.app_id, "read_email", "not_connected", str(exc))
        except Exception as exc:
            return OperationResult(False, self.app_id, "read_email", MessageStatus.FAILED.value, redact_secrets(str(exc)))

    @staticmethod
    def _build_raw_mime(to_addr: str, subject: str, body: str) -> str:
        msg = EmailMessage()
        msg["To"] = to_addr
        msg["Subject"] = subject
        msg.set_content(body)
        return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

    def create_draft(self, to_addr: str, subject: str, body: str) -> OperationResult:
        try:
            raw = self._build_raw_mime(to_addr, subject, body)
            data = self._call("POST", "/drafts", {"message": {"raw": raw}})
            did = str(data.get("id") or "")
            self.connections.log_operation(self.app_id, "create_draft", "ok", f"Draft created (id={did[:16]})")
            return OperationResult(True, self.app_id, "create_draft", MessageStatus.PREPARED.value, f"Draft created for {to_addr}.", external_id=did)
        except PermissionError as exc:
            return OperationResult(False, self.app_id, "create_draft", "not_connected", str(exc))
        except Exception as exc:
            return OperationResult(False, self.app_id, "create_draft", MessageStatus.FAILED.value, redact_secrets(str(exc)))

    def send_email(self, to_addr: str, subject: str, body: str) -> OperationResult:
        """Caller MUST enforce Level 2 confirmation before invoking send_email."""
        idem_key = self.connections.make_idempotency_key(self.app_id, to_addr, f"{subject}|{body}")
        prior = self.connections.check_idempotency(idem_key)
        if prior and prior["status"] in (MessageStatus.SUBMITTED.value, MessageStatus.ACCEPTED.value):
            return OperationResult(True, self.app_id, "send_email", prior["status"], "Duplicate email send prevented.", external_id=prior["externalId"])
        try:
            self.connections.record_idempotency(idem_key, self.app_id, MessageStatus.SUBMITTED.value)
            raw = self._build_raw_mime(to_addr, subject, body)
            data = self._call("POST", "/messages/send", {"raw": raw})
            mid = str(data.get("id") or "")
            status = MessageStatus.ACCEPTED.value if mid else MessageStatus.FAILED.value
            self.connections.record_idempotency(idem_key, self.app_id, status, mid)
            self.connections.log_operation(self.app_id, "send_email", status, f"To {to_addr} (id={mid[:16]})")
            return OperationResult(bool(mid), self.app_id, "send_email", status, f"Email accepted by Gmail API (ID: {mid})." if mid else "Missing message ID.", external_id=mid)
        except PermissionError as exc:
            return OperationResult(False, self.app_id, "send_email", "not_connected", str(exc))
        except Exception as exc:
            msg = redact_secrets(str(exc))
            self.connections.record_idempotency(idem_key, self.app_id, MessageStatus.FAILED.value)
            return OperationResult(False, self.app_id, "send_email", MessageStatus.FAILED.value, msg)
