"""MITRA 7 modular API-first background application connectors."""
from .base import ConnectorBase, MessageStatus, OperationResult
from .calendar_connector import CalendarConnector
from .github_connector import GitHubConnector
from .gmail_connector import GmailConnector
from .outlook_connector import OutlookConnector
from .whatsapp_connector import WhatsAppConnector

__all__ = [
    "ConnectorBase",
    "MessageStatus",
    "OperationResult",
    "WhatsAppConnector",
    "GmailConnector",
    "OutlookConnector",
    "CalendarConnector",
    "GitHubConnector",
]
