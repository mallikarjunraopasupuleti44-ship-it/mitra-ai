"""Safe Action Executor with centralized Permission Engine evaluation & independent verification.

Every tool call passes through:
  Schema Validation -> Permission Evaluation (0..3) -> Bound Approval (if level 2)
  -> Cooperative Cancellation Check -> Execution -> Independent Verification -> Redacted Audit.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from .contracts import CancellationToken, PermissionLevel, VerificationResult
from .core import MitraProblem
from .security_engine import evaluate_tool_permission, redact_secrets
from .tools.registry import ToolSpec


def validate_tool_args(spec: ToolSpec, args: dict[str, Any]) -> tuple[bool, str]:
    if not isinstance(args, dict):
        return False, "Tool arguments must be a JSON object."
    allowed_keys = set(spec.parameters.keys())
    unknown = [k for k in args.keys() if k not in allowed_keys]
    if unknown:
        return False, f"Unexpected argument(s) for {spec.name}: {', '.join(unknown)}"
    return True, ""


def verify_execution(tool_name: str, args: dict[str, Any], output: str) -> VerificationResult:
    """Independent post-execution verification (a model saying 'done' is never sufficient)."""
    out = str(output or "")
    low = out.lower()
    if low.startswith("error:") or "failed" in low[:25]:
        return VerificationResult(ok=False, evidence=redact_secrets(out[:300]), rule="no_error_prefix")

    if tool_name == "write_document":
        raw_p = str(args.get("path") or "")
        if raw_p:
            p = Path(raw_p)
            if p.is_absolute() and not p.exists():
                return VerificationResult(ok=False, evidence=f"Expected file does not exist: {p}", rule="file_exists")
            if p.is_absolute() and p.exists():
                return VerificationResult(ok=True, evidence=f"Verified file on disk ({p.stat().st_size} bytes)", rule="file_exists")

    if tool_name == "delete_file":
        raw_p = str(args.get("path") or "")
        if raw_p:
            p = Path(raw_p)
            if p.is_absolute() and p.exists():
                return VerificationResult(ok=False, evidence=f"File still exists after delete: {p}", rule="file_absent")

    if tool_name in ("create_zip", "extract_zip"):
        raw_d = str(args.get("dest") or "")
        if raw_d:
            p = Path(raw_d)
            if p.is_absolute() and not p.exists():
                return VerificationResult(ok=False, evidence=f"Archive destination missing: {p}", rule="dest_exists")

    return VerificationResult(ok=True, evidence=redact_secrets(out[:240] or "Executed cleanly"), rule="handler_succeeded")


class SafeActionExecutor:
    def __init__(self, registry: dict[str, ToolSpec]) -> None:
        self.registry = registry

    def execute(
        self,
        tool_name: str,
        args: dict[str, Any],
        context: dict[str, Any],
        thought: str = "",
        cancel_token: CancellationToken | None = None,
        request_approval: Callable[[str, str, str, dict[str, Any]], bool] | None = None,
        on_audit: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        if cancel_token and cancel_token.cancelled:
            return {"status": "cancelled", "output": cancel_token.reason or "Cancelled.", "risk": "low", "verification": VerificationResult(False, "Cancelled before execution").to_dict()}

        spec = self.registry.get(tool_name)
        if spec is None:
            return {
                "status": "failed",
                "output": f"Unknown tool '{tool_name}'. Available: {', '.join(self.registry.keys())}",
                "risk": "blocked",
                "verification": VerificationResult(False, "Unknown tool").to_dict(),
            }

        ok_schema, schema_err = validate_tool_args(spec, args)
        if not ok_schema:
            return {
                "status": "failed",
                "output": f"Invalid arguments: {schema_err}",
                "risk": "blocked",
                "verification": VerificationResult(False, schema_err, "schema_validation").to_dict(),
            }

        perm, perm_reason = evaluate_tool_permission(tool_name, args, context)
        if perm == PermissionLevel.BLOCKED:
            msg = f"BLOCKED ({perm_reason})"
            if on_audit:
                on_audit(redact_secrets(f"BLK agent:{tool_name} — {perm_reason}"))
            return {
                "status": "blocked",
                "output": msg,
                "risk": perm.label,
                "verification": VerificationResult(False, msg, "permission_blocked").to_dict(),
            }

        if perm == PermissionLevel.EXPLICIT_CONFIRMATION:
            if not request_approval:
                return {
                    "status": "blocked",
                    "output": f"Confirmation required for '{tool_name}' ({perm_reason}), but no approval handler is available.",
                    "risk": perm.label,
                    "verification": VerificationResult(False, "No approval handler", "approval_required").to_dict(),
                }
            detail = (
                f"Tool: {tool_name}\nPermission: LEVEL 2 ({perm_reason})\n"
                f"Arguments:\n{redact_secrets(json.dumps(args, indent=2, ensure_ascii=False))}\n"
                f"Reason: {thought}"
            )
            approved = bool(request_approval(f"Approve: {tool_name}", detail, tool_name, args))
            if not approved or (cancel_token and cancel_token.cancelled):
                obs = f"USER_DECLINED: Approval declined or cancelled for {tool_name}."
                if on_audit:
                    on_audit(redact_secrets(f"DECLINED agent:{tool_name}"))
                return {
                    "status": "declined",
                    "output": obs,
                    "risk": perm.label,
                    "verification": VerificationResult(False, obs, "user_declined").to_dict(),
                }

        try:
            raw_out = spec.handler(args, context)
            redacted = redact_secrets(str(raw_out))
            ver = verify_execution(tool_name, args, redacted)
            status = "completed" if ver.ok else "failed"
            if on_audit:
                prefix = "OK  " if ver.ok else "ERR "
                on_audit(redact_secrets(f"{prefix}agent:{tool_name} — {ver.evidence[:120]}"))
            return {"status": status, "output": redacted[:4000], "risk": perm.label, "verification": ver.to_dict()}
        except MitraProblem as exc:
            err = redact_secrets(exc.message)
            if on_audit:
                on_audit(redact_secrets(f"ERR agent:{tool_name} — {err[:120]}"))
            return {"status": "failed", "output": f"ERROR: {err}", "risk": perm.label, "verification": VerificationResult(False, err, "exception").to_dict()}
        except Exception as exc:
            err = redact_secrets(str(exc))
            if on_audit:
                on_audit(redact_secrets(f"ERR agent:{tool_name} — {err[:120]}"))
            return {"status": "failed", "output": f"ERROR: {err}", "risk": perm.label, "verification": VerificationResult(False, err, "exception").to_dict()}
