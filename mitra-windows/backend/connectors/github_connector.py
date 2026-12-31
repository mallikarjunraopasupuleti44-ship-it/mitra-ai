"""Official GitHub REST API v3 background connector."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any

from ..connection_manager import ConnectionManager
from ..security_engine import redact_secrets
from .base import ConnectorBase, OperationResult

_GH_BASE = "https://api.github.com"


class GitHubConnector(ConnectorBase):
    app_id = "github"

    def __init__(self, connections: ConnectionManager, http_fn: Any = None) -> None:
        super().__init__(connections)
        self._http_fn = http_fn

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 15.0) -> Any:
        token = self.credentials().get("access_token", "").strip()
        if not token:
            raise PermissionError("GitHub account is not connected (add Personal Access Token in Settings -> Connected Applications).")
        url = f"{_GH_BASE}{path}"
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "MITRA-7-Windows",
            "Content-Type": "application/json",
        }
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

    def list_repos(self, per_page: int = 10) -> OperationResult:
        try:
            data = self._call("GET", f"/user/repos?sort=updated&per_page={max(1, min(30, per_page))}")
            repos = [{"name": r.get("full_name", ""), "private": bool(r.get("private")), "url": r.get("html_url", "")} for r in (data or [])]
            self.connections.log_operation(self.app_id, "list_repos", "ok", f"Listed {len(repos)} repo(s)")
            return OperationResult(True, self.app_id, "list_repos", "ok", f"Found {len(repos)} GitHub repository(ies).", data={"repos": repos})
        except PermissionError as exc:
            return OperationResult(False, self.app_id, "list_repos", "not_connected", str(exc))
        except Exception as exc:
            return OperationResult(False, self.app_id, "list_repos", "failed", redact_secrets(str(exc)))

    def list_issues(self, repo_full_name: str, per_page: int = 10) -> OperationResult:
        try:
            safe_repo = "/".join(urllib.parse.quote(p, safe="") for p in repo_full_name.split("/")[:2])
            data = self._call("GET", f"/repos/{safe_repo}/issues?state=open&per_page={max(1, min(30, per_page))}")
            issues = [{"number": i.get("number"), "title": i.get("title", "")} for i in (data or [])]
            self.connections.log_operation(self.app_id, "list_issues", "ok", f"Listed {len(issues)} issue(s) on {repo_full_name}")
            return OperationResult(True, self.app_id, "list_issues", "ok", f"Found {len(issues)} open issue(s).", data={"issues": issues})
        except PermissionError as exc:
            return OperationResult(False, self.app_id, "list_issues", "not_connected", str(exc))
        except Exception as exc:
            return OperationResult(False, self.app_id, "list_issues", "failed", redact_secrets(str(exc)))

    def create_issue(self, repo_full_name: str, title: str, body: str = "") -> OperationResult:
        """Caller MUST enforce Level 2 confirmation before creating GitHub issues."""
        try:
            safe_repo = "/".join(urllib.parse.quote(p, safe="") for p in repo_full_name.split("/")[:2])
            data = self._call("POST", f"/repos/{safe_repo}/issues", {"title": title, "body": body})
            num = str(data.get("number") or "")
            self.connections.log_operation(self.app_id, "create_issue", "ok", f"Created #{num} on {repo_full_name}")
            return OperationResult(True, self.app_id, "create_issue", "ok", f"Created issue #{num} on {repo_full_name}.", external_id=num)
        except PermissionError as exc:
            return OperationResult(False, self.app_id, "create_issue", "not_connected", str(exc))
        except Exception as exc:
            return OperationResult(False, self.app_id, "create_issue", "failed", redact_secrets(str(exc)))
