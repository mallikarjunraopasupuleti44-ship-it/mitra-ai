"""Base contracts for MITRA 7 background API connectors."""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any

from ..connection_manager import ConnectionManager


class MessageStatus(str, enum.Enum):
    PREPARED = "prepared"
    SUBMITTED = "submitted"
    ACCEPTED = "accepted"
    DELIVERED = "delivered"
    FAILED = "failed"


@dataclass
class OperationResult:
    ok: bool
    app_id: str
    operation: str
    status: str  # MessageStatus value or ok/error/unsupported/needs_clarification
    summary: str
    external_id: str = ""
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "appId": self.app_id,
            "operation": self.operation,
            "status": self.status,
            "summary": self.summary,
            "externalId": self.external_id,
            "data": self.data,
        }


class ConnectorBase:
    app_id: str = ""

    def __init__(self, connections: ConnectionManager) -> None:
        self.connections = connections

    def info(self) -> dict[str, Any]:
        return self.connections.get_connection(self.app_id)

    def is_connected(self) -> bool:
        return bool(self.info().get("connected"))

    def credentials(self) -> dict[str, str]:
        return self.connections.get_credentials(self.app_id)
