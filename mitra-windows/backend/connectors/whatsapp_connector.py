"""WhatsApp background connector (Official Meta WhatsApp Business Cloud API).

Honesty & safety guarantees:
- Meta provides NO official personal-account WhatsApp messaging API.
- If the user has NOT connected an eligible WhatsApp Business Cloud API account
  (phone_number_id + access_token stored in Windows Credential Manager), this connector
  refuses to fake success and clearly reports the limitation.
- Contact resolution uses user-approved mappings in ConnectionManager and asks for
  clarification when multiple contacts share the same name.
- Enforces idempotency digests to prevent duplicate sends during retries.
- Strictly distinguishes PREPARED -> SUBMITTED -> ACCEPTED -> DELIVERED -> FAILED.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from ..connection_manager import ConnectionManager
from ..security_engine import redact_secrets
from .base import ConnectorBase, MessageStatus, OperationResult

_PHONE_RE = re.compile(r"^\+?[0-9]{8,15}$")


class WhatsAppConnector(ConnectorBase):
    app_id = "whatsapp"
    graph_version = "v21.0"

    def __init__(self, connections: ConnectionManager, http_fn: Any = None) -> None:
        super().__init__(connections)
        self._http_fn = http_fn

    def resolve_recipient(self, recipient_name: str) -> tuple[list[dict[str, Any]], str]:
        """Resolve a display name or E.164 phone number to approved recipient candidates."""
        raw = (recipient_name or "").strip()
        cleaned_digits = re.sub(r"[\s\-()]", "", raw)
        if _PHONE_RE.match(cleaned_digits):
            return [{"displayName": raw, "address": cleaned_digits.lstrip("+")}], "exact_phone"
        matches = self.connections.resolve_contact(self.app_id, raw)
        if len(matches) == 1:
            return matches, "unique_mapping"
        if len(matches) > 1:
            return matches, "ambiguous"
        return [], "not_found"

    def send_message(
        self,
        recipient_phone: str,
        message_text: str,
        idem_key: str = "",
        timeout: float = 20.0,
    ) -> OperationResult:
        """Send text via official WhatsApp Business Cloud API without opening any window."""
        phone = re.sub(r"[^0-9]", "", str(recipient_phone or ""))
        msg = (message_text or "").strip()
        if not phone or not msg:
            return OperationResult(False, self.app_id, "send_message", MessageStatus.FAILED.value, "Recipient phone and message text are required.")

        creds = self.credentials()
        phone_id = creds.get("phone_number_id", "").strip()
        token = creds.get("access_token", "").strip()
        if not phone_id or not token:
            return OperationResult(
                False,
                self.app_id,
                "send_message",
                "unsupported_not_connected",
                "No official WhatsApp Business Cloud API account is connected. Meta does not offer an official personal-account WhatsApp messaging API.",
            )

        key = idem_key or self.connections.make_idempotency_key(self.app_id, phone, msg)
        prior = self.connections.check_idempotency(key)
        if prior and prior["status"] in (MessageStatus.SUBMITTED.value, MessageStatus.ACCEPTED.value, MessageStatus.DELIVERED.value):
            return OperationResult(
                True,
                self.app_id,
                "send_message",
                prior["status"],
                f"Duplicate send prevented (already {prior['status']}).",
                external_id=prior["externalId"],
                data={"deduplicated": True, "idempotencyKey": key},
            )

        # Record SUBMITTED before network call so crash/retry won't double-send blindly
        self.connections.record_idempotency(key, self.app_id, MessageStatus.SUBMITTED.value)
        url = f"https://graph.facebook.com/{self.graph_version}/{phone_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": phone,
            "type": "text",
            "text": {"preview_url": False, "body": msg},
        }
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        try:
            if self._http_fn is not None:
                resp_data = self._http_fn(url, payload, headers, timeout)
            else:
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    resp_data = json.loads(resp.read().decode("utf-8"))

            msgs = resp_data.get("messages") or []
            wamid = str(msgs[0].get("id") or "") if msgs else ""
            if not wamid:
                self.connections.record_idempotency(key, self.app_id, MessageStatus.FAILED.value)
                self.connections.log_operation(self.app_id, "send_message", "failed", "API response missing message ID.")
                return OperationResult(False, self.app_id, "send_message", MessageStatus.FAILED.value, "WhatsApp API response did not include an acceptance message ID.")

            # Note: API returning a wamid proves ACCEPTED by service — NOT yet DELIVERED (delivery requires webhook receipt)
            self.connections.record_idempotency(key, self.app_id, MessageStatus.ACCEPTED.value, wamid)
            self.connections.log_operation(self.app_id, "send_message", "accepted", f"Accepted by WhatsApp Business API (id={wamid[:24]})")
            return OperationResult(
                True,
                self.app_id,
                "send_message",
                MessageStatus.ACCEPTED.value,
                f"Message accepted by WhatsApp Business API (ID: {wamid}). Delivery receipt requires a configured webhook.",
                external_id=wamid,
                data={"idempotencyKey": key, "deliveryVerified": False},
            )
        except urllib.error.HTTPError as exc:
            err_body = redact_secrets(exc.read().decode("utf-8", errors="replace")[:300])
            self.connections.record_idempotency(key, self.app_id, MessageStatus.FAILED.value)
            self.connections.log_operation(self.app_id, "send_message", "failed", f"HTTP {exc.code}: {err_body}")
            return OperationResult(False, self.app_id, "send_message", MessageStatus.FAILED.value, f"WhatsApp Business API rejected request (HTTP {exc.code}).")
        except Exception as exc:
            err_msg = redact_secrets(str(exc))
            self.connections.record_idempotency(key, self.app_id, MessageStatus.FAILED.value)
            self.connections.log_operation(self.app_id, "send_message", "failed", err_msg)
            return OperationResult(False, self.app_id, "send_message", MessageStatus.FAILED.value, f"WhatsApp Business API request failed: {err_msg}")
