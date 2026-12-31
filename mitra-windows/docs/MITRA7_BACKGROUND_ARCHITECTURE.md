# MITRA 7 — API-First Background Execution Architecture

MITRA 7 executes authorized operations internally **without interrupting your active window, mouse cursor, keyboard, or terminal** whenever a background path is supported.

## 6-Tier Execution Priority (`backend/execution_router.py`)

| Priority | Strategy | Examples |
| ---: | --- | --- |
| 1 | `OFFICIAL_API` | WhatsApp Business Cloud API, Gmail API, Microsoft Graph (Outlook), Google Calendar API, GitHub REST API |
| 2 | `DIRECT_OS_API` | CoreAudio volume, battery/CPU/RAM telemetry, Win32 `LockWorkStation`, canonical filesystem ops, Recycle Bin (`send2trash`) |
| 3 | `NATIVE_PYTHON_SUBPROCESS` | Hidden developer commands via `CREATE_NO_WINDOW` + `STARTUPINFO(SW_HIDE)`, `shell=False` |
| 4 | `HEADLESS_BROWSER` | Isolated MITRA-managed Playwright Chromium profile (`%APPDATA%\Mitra\BrowserProfile`), `headless=True` default |
| 5 | `BACKGROUND_UIA` | Semantic Windows UI Automation controls where genuinely supported |
| 6 | `VISIBLE_AUTOMATION` | Last resort only — **never invoked silently**; requires explicit user consent |

## Execution Modes

- **`background_first` (default):** Selects lowest-priority-number background method (1–5). If only visible automation exists, asks permission first.
- **`background_only`:** Never opens visible windows, moves the mouse, or touches the keyboard; honestly reports unsupported operations.
- **`interactive`:** Permits visible automation when authorized by the Permission Engine.

## Application-Specific Limitations (Honest Disclosure)

| Application | Background Method | Real Limitation |
| --- | --- | --- |
| **WhatsApp** | Official Meta WhatsApp Business Cloud API (`v21.0`) | **No official personal-account WhatsApp messaging API exists.** Requires a Business Cloud `phone_number_id` + `access_token`. API acceptance returns `wamid` (`accepted`), NOT `delivered` (delivery receipts require a webhook). Ambiguous names (e.g., two `"Sathvika"` contacts) force clarification. |
| **Gmail** | Official Gmail REST API (OAuth 2.0) | Requires user-supplied OAuth access token in Windows Credential Manager. |
| **Outlook** | Official Microsoft Graph API (MSAL/OAuth 2.0) | Requires user-supplied Graph access token in Windows Credential Manager. |
| **Google Calendar** | Official Calendar API v3 | Requires OAuth access token in Windows Credential Manager. |
| **GitHub** | Official GitHub REST API v3 | Requires Personal Access Token in Windows Credential Manager. |
| **Google Drive / OneDrive** | Connection stubs (`status_only`) | Credential storage & UI wired; file-sync read/write adapters not yet implemented. |
| **Telegram** | Bot API stub | Bot-to-user only; no personal-account messaging API. |
| **Headless Browser** | Playwright Chromium (`chromium-1223`/`1255` detected locally) | Uses isolated `%APPDATA%\Mitra\BrowserProfile`; never extracts cookies from personal Chrome/Edge. |

## Security & Concurrency

- **Zero secrets in SQLite/logs:** All connector tokens/keys are stored exclusively via `keyring` (`MITRA7-Connector-<app_id>`).
- **Idempotency ledger:** SHA-256 `(app, recipient, message, 5-min bucket)` prevents duplicate sends during retries.
- **Hidden subprocesses:** `BackgroundExecutor.run_hidden_subprocess()` uses `CREATE_NO_WINDOW` + `SW_HIDE`, `shell=False`, and `redact_secrets()`.
- **Per-resource locks:** Concurrent workers serialize mutations targeting the same `resource_key` while running independent tasks in parallel.
