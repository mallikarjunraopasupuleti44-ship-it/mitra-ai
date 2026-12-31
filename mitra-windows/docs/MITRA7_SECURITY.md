# MITRA 7 — Security & Privacy Model

## 4-Level Permission Engine (`backend/security_engine.py`)

Risk is determined from validated tool names, parsed arguments, and action semantics — never from language-model prose:

| Level | Policy | Examples |
| --- | --- | --- |
| `0` — READ_ONLY | Allowed automatically | Read telemetry, list approved project files, read window title, search memory. |
| `1` — LOW_RISK_REVERSIBLE | Allowed automatically (audited) | Open installed apps, adjust volume, open standard folders, create a note. |
| `2` — EXPLICIT_CONFIRMATION | Requires task-bound `#approvalOverlay` modal | Delete files (sent to Recycle Bin via `FOF_ALLOWUNDO`), modify existing code, run non-allowlisted commands, WhatsApp message drafts, submit web forms, screen read/screenshot commands. |
| `3` — BLOCKED | Always denied | Credential theft, security bypass, `ExecutionPolicy Bypass`, destructive shell chaining (`;`, `&&`, `||`, `|`, backticks), `rm -rf`, `format`, `iex`, protected Windows system directories (`C:\Windows`, `C:\Program Files`, etc.), `.env` / SSH / keyring files. |

## Key Hardening Controls

1. **Task-Bound Expiring Single-Use Approvals (`ApprovalManager`):**
   - Each approval is bound to `(approval_id, task_id, step_id, action, args_sha256)` with a 180s TTL.
   - Replaying a consumed approval ID returns `False`.
   - Changing action arguments invalidates the binding.
   - Interactive and background tasks never share a single global approval event.
2. **Terminal & Command Safety (`validate_command`):**
   - Rejects unsafe chaining/metacharacters (`;`, `&`, `|`, `` ` ``, `$()`, redirection), PowerShell `-EncodedCommand`, `-ExecutionPolicy Bypass`, `Invoke-Expression`, and unallowlisted executables.
   - Allowlisted read-only commands execute via direct `argv` lists with `shell=False`.
3. **Filesystem Safety (`validate_filesystem_path`):**
   - Resolves canonical paths, prevents traversal outside allowed roots, checks Windows symlinks/junctions/reparse points, blocks sensitive files (`.env`, `id_rsa`, `.pem`, `Credentials`, `keychain`, etc.), and blocks protected OS directories.
   - `delete_file_safe` uses Windows Recycle Bin (`SHFileOperationW` with `FOF_ALLOWUNDO`) instead of hard deletion.
4. **Browser / SSRF Safety (`backend/tools/browser_tools.py`):**
   - Enforces `http`/`https` schemes only.
   - Blocks loopback (`127.0.0.1`, `localhost`, `::1`), RFC1918 private networks, and link-local/cloud metadata (`169.254.169.254`) on both initial URLs **and HTTP redirects** (`_SafeRedirectHandler` + Playwright route guard).
5. **Prompt Injection Defense:**
   - All webpage, document, and OCR/screen outputs are scanned for injection phrases (`detect_prompt_injection`) and wrapped inside `<UNTRUSTED_DATA source="...">...</UNTRUSTED_DATA>`.
   - Untrusted content can never change permission rules or invoke tools directly.
6. **Secret Handling & Storage Honesty:**
   - `redact_secrets()` strips API keys, bearer tokens, passwords, and sensitive strings from logs, audit history, and task step inputs/outputs.
   - Optional cloud API keys are stored in Windows Credential Manager (`MITRA7-Windows`, legacy read fallback `MITRA6-Windows`), never in SQLite.
   - Windows DPAPI helper functions (`protect_local_bytes` / `unprotect_local_bytes`) are available in `backend/secrets_store.py`.
   - **Honesty disclosure:** `%APPDATA%\Mitra\local.sqlite` itself is **not** full-database encrypted (uses local OS account ACLs + `PRAGMA secure_delete=ON`).
7. **Hardened Dev Server (`server.py`):**
   - The normal desktop app (`MITRA.exe` / `desktop_shell.py`) runs **no network port at all**.
   - Optional `server.py` binds exclusively to `127.0.0.1`, validates `Host` and `Origin` headers (returns `403` on mismatch), generates a per-session CSPRNG token (`X-MITRA-Token` / `Authorization: Bearer` / SSE `?token=`), and returns `401` on unauthenticated `/api/*` requests (except `/api/health`).
8. **Emergency Stop:**
   - Works independently of LLM availability via tray menu, UI button, `Ctrl+Alt+M`/barge-in phrases (`"stop"`, `"mitra stop"`, `"ఆపు"`, `"ఒక్క నిమిషం"`), cancelling active `CancellationToken`, pending approvals, speech playback, and background tasks immediately.
