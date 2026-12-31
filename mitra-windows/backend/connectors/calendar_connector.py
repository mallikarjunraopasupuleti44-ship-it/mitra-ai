"""Official Google Calendar API v3 background connector."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from ..connection_manager import ConnectionManager
from ..security_engine import redact_secrets
from .base import ConnectorBase, OperationResult

_GCAL_BASE = "https://www.googleapis.com/calendar/v3/calendars/primary/events"


class CalendarConnector(ConnectorBase):
    app_id = "calendar"

    def __init__(self, connections: ConnectionManager, http_fn: Any = None) -> None:
        super().__init__(connections)
        self._http_fn = http_fn

    def _call(self, method: str, url: str, body: dict[str, Any] | None = None, timeout: float = 15.0) -> dict[str, Any]:
        token = self.credentials().get("access_token", "").strip()
        if not token:
            raise PermissionError("Google Calendar is not connected (add OAuth access token in Settings -> Connected Applications).")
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

    def list_events(self, max_results: int = 10) -> OperationResult:
        try:
            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            qs = urllib.parse.urlencode({"timeMin": now_iso, "maxResults": max(1, min(30, max_results)), "singleEvents": "true", "orderBy": "startTime"})
            data = self._call("GET", f"{_GCAL_BASE}?{qs}")
            events = [
                {
                    "id": e.get("id", ""),
                    "summary": e.get("summary", "(No title)"),
                    "start": (e.get("start") or {}).get("dateTime") or (e.get("start") or {}).get("date", ""),
                }
                for e in (data.get("items") or [])
            ]
            self.connections.log_operation(self.app_id, "list_events", "ok", f"Listed {len(events)} event(s)")
            return OperationResult(True, self.app_id, "list_events", "ok", f"Found {len(events)} upcoming event(s).", data={"events": events})
        except PermissionError as exc:
            return OperationResult(False, self.app_id, "list_events", "not_connected", str(exc))
        except Exception as exc:
            return OperationResult(False, self.app_id, "list_events", "failed", redact_secrets(str(exc)))

    def create_event(self, summary: str, start_iso: str, end_iso: str) -> OperationResult:
        """Caller MUST enforce Level 2 confirmation before creating calendar events."""
        try:
            payload = {
                "summary": summary,
                "start": {"dateTime": start_iso},
                "end": {"dateTime": end_iso},
            }
            data = self._call("POST", _GCAL_BASE, payload)
            eid = str(data.get("id") or "")
            self.connections.log_operation(self.app_id, "create_event", "ok", f"Created event '{summary}'")
            return OperationResult(True, self.app_id, "create_event", "ok", f"Calendar event '{summary}' created.", external_id=eid)
        except PermissionError as exc:
            return OperationResult(False, self.app_id, "create_event", "not_connected", str(exc))
        except Exception as exc:
            return OperationResult(False, self.app_id, "create_event", "failed", redact_secrets(str(exc)))
