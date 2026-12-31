"""Official Microsoft Graph Mail connector for Outlook (OAuth access token via MSAL/Keyring)."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any

from ..connection_manager import ConnectionManager
from ..security_engine import redact_secrets, wrap_untrusted_content
from .base import ConnectorBase, MessageStatus, OperationResult

_GRAPH_BASE = "https://graph.microsoft.com/v1.0/me"


class OutlookConnector(ConnectorBase):
    app_id = "outlook"

    def __init__(self, connections: ConnectionManager, http_fn: Any = None) -> None:
        super().__init__(connections)
        self._http_fn = http_fn

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 20.0) -> dict[str, Any]:
        token = self.credentials().get("access_token", "").strip()
        if not token:
            raise PermissionError("Outlook account is not connected (add Microsoft Graph access token in Settings -> Connected Applications).")
        url = f"{_GRAPH_BASE}{path}"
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
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else {}

    def search_emails(self, query: str, max_results: int = 5) -> OperationResult:
        try:
            q = urllib.parse.quote(query or "")
            path = f"/messages?$top={max(1, min(20, max_results))}&$select=id,subject,from,receivedDateTime,bodyPreview"
            if q:
                path += f"&$search=%22{q}%22"
            data = self._call("GET", path)
            items = [
                {
                    "id": m.get("id", ""),
                    "subject": m.get("subject", ""),
                    "from": ((m.get("from") or {}).get("emailAddress") or {}).get("address", ""),
                    "preview": wrap_untrusted_content("outlook", str(m.get("bodyPreview") or "")),
                }
                for m in (data.get("value") or [])
            ]
            self.connections.log_operation(self.app_id, "search_emails", "ok", f"Found {len(items)} message(s)")
            return OperationResult(True, self.app_id, "search_emails", "ok", f"Found {len(items)} Outlook email(s).", data={"messages": items})
        except PermissionError as exc:
            return OperationResult(False, self.app_id, "search_emails", "not_connected", str(exc))
        except Exception as exc:
            return OperationResult(False, self.app_id, "search_emails", MessageStatus.FAILED.value, redact_secrets(str(exc)))

    def create_draft(self, to_addr: str, subject: str, body: str) -> OperationResult:
        try:
            payload = {
                "subject": subject,
                "body": {"contentType": "Text", "content": body},
                "toRecipients": [{"emailAddress": {"address": to_addr}}],
            }
            data = self._call("POST", "/messages", payload)
            did = str(data.get("id") or "")
            self.connections.log_operation(self.app_id, "create_draft", "ok", f"Draft created for {to_addr}")
            return OperationResult(True, self.app_id, "create_draft", MessageStatus.PREPARED.value, f"Outlook draft created for {to_addr}.", external_id=did)
        except PermissionError as exc:
            return OperationResult(False, self.app_id, "create_draft", "not_connected", str(exc))
        except Exception as exc:
            return OperationResult(False, self.app_id, "create_draft", MessageStatus.FAILED.value, redact_secrets(str(exc)))

    def send_email(self, to_addr: str, subject: str, body: str) -> OperationResult:
        """Caller MUST enforce Level 2 confirmation before invoking send_email."""
        idem_key = self.connections.make_idempotency_key(self.app_id, to_addr, f"{subject}|{body}")
        prior = self.connections.check_idempotency(idem_key)
        if prior and prior["status"] in (MessageStatus.SUBMITTED.value, MessageStatus.ACCEPTED.value):
            return OperationResult(True, self.app_id, "send_email", prior["status"], "Duplicate Outlook send prevented.")
        try:
            self.connections.record_idempotency(idem_key, self.app_id, MessageStatus.SUBMITTED.value)
            payload = {
                "message": {
                    "subject": subject,
                    "body": {"contentType": "Text", "content": body},
                    "toRecipients": [{"emailAddress": {"address": to_addr}}],
                },
                "saveToSentItems": True,
            }
            self._call("POST", "/sendMail", payload)
            self.connections.record_idempotency(idem_key, self.app_id, MessageStatus.ACCEPTED.value)
            self.connections.log_operation(self.app_id, "send_email", "accepted", f"Submitted to Graph sendMail for {to_addr}")
            return OperationResult(True, self.app_id, "send_email", MessageStatus.ACCEPTED.value, f"Email accepted by Microsoft Graph for {to_addr}.")
        except PermissionError as exc:
            return OperationResult(False, self.app_id, "send_email", "not_connected", str(exc))
        except Exception as exc:
            self.connections.record_idempotency(idem_key, self.app_id, MessageStatus.FAILED.value)
            return OperationResult(False, self.app_id, "send_email", MessageStatus.FAILED.value, redact_secrets(str(exc)))
