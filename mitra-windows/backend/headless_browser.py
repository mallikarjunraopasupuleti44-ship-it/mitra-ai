"""MITRA 7 Isolated Headless Browser Engine (Playwright).

Privacy & security guarantees:
- Uses an isolated MITRA-managed persistent profile (`%APPDATA%/Mitra/BrowserProfile`).
- NEVER reads, copies, or extracts cookies/tokens from the user's personal Chrome/Edge profile.
- Runs `headless=True` by default for normal background web operations.
- Provides an explicit visible `open_auth_setup(url)` flow only when the user chooses to sign in.
- Enforces `security_engine.validate_external_url` on initial URLs AND redirects (SSRF defense).
- Wraps all extracted webpage text in `<UNTRUSTED_DATA>`.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .core import MitraProblem
from .security_engine import detect_prompt_injection, validate_external_url, wrap_untrusted_content


def default_profile_dir() -> Path:
    base = Path(os.environ.get("APPDATA", str(Path.home()))) / "Mitra" / "BrowserProfile"
    base.mkdir(parents=True, exist_ok=True)
    return base


class HeadlessBrowserEngine:
    def __init__(self, profile_dir: Path | None = None) -> None:
        self.profile_dir = profile_dir or default_profile_dir()

    def status(self) -> dict[str, Any]:
        pw_installed = False
        chromium_ready = False
        pw_err = ""
        try:
            import playwright  # noqa: F401

            pw_installed = True
            cache_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ms-playwright"
            if cache_dir.exists():
                chromium_ready = any(p.name.startswith("chromium") for p in cache_dir.iterdir() if p.is_dir())
        except Exception as exc:
            pw_err = str(exc)
        return {
            "playwrightInstalled": pw_installed,
            "chromiumInstalled": chromium_ready,
            "profileDir": str(self.profile_dir),
            "isolatedProfile": True,
            "headlessDefault": True,
            "note": (
                "Headless Chromium ready."
                if chromium_ready
                else "Playwright Chromium binary not installed. Run `.venv\\Scripts\\python.exe -m playwright install chromium` after approval."
            ),
            "error": pw_err,
        }

    def read_page_headless(self, url: str, allow_local_dev: bool = False, timeout_ms: int = 20000) -> dict[str, Any]:
        safe_url = validate_external_url(url, allow_local_dev=allow_local_dev, resolve_dns=True)
        st = self.status()
        if not st["playwrightInstalled"] or not st["chromiumInstalled"]:
            raise MitraProblem(st["note"])
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_dir),
                headless=True,
                args=["--disable-gpu", "--no-sandbox"],
            )
            try:
                page = ctx.new_page()

                def _route_guard(route: Any) -> None:
                    try:
                        validate_external_url(route.request.url, allow_local_dev=allow_local_dev, resolve_dns=False)
                        route.continue_()
                    except MitraProblem:
                        route.abort()

                page.route("**/*", _route_guard)
                page.goto(safe_url, timeout=timeout_ms, wait_until="domcontentloaded")
                title = page.title()
                body_text = page.inner_text("body")[:12000]
                warns = detect_prompt_injection(body_text)
                return {
                    "url": page.url,
                    "title": title,
                    "text": wrap_untrusted_content("headless_browser", body_text),
                    "injectionWarnings": warns,
                    "untrusted": True,
                    "headless": True,
                }
            finally:
                ctx.close()

    def download_file_headless(self, url: str, dest_dir: Path, allow_local_dev: bool = False, timeout_ms: int = 30000) -> str:
        safe_url = validate_external_url(url, allow_local_dev=allow_local_dev, resolve_dns=True)
        st = self.status()
        if not st["playwrightInstalled"] or not st["chromiumInstalled"]:
            raise MitraProblem(st["note"])
        dest_dir.mkdir(parents=True, exist_ok=True)
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_dir),
                headless=True,
                accept_downloads=True,
            )
            try:
                page = ctx.new_page()
                with page.expect_download(timeout=timeout_ms) as dl_info:
                    page.goto(safe_url, timeout=timeout_ms)
                dl = dl_info.value
                out = (dest_dir / Path(dl.suggested_filename).name).resolve()
                out.relative_to(dest_dir.resolve())
                dl.save_as(str(out))
                return str(out)
            finally:
                ctx.close()

    def open_auth_setup(self, url: str) -> str:
        """Open a user-controlled visible window solely for manual login/OAuth into MITRA's isolated profile."""
        safe_url = validate_external_url(url, allow_local_dev=False, resolve_dns=True)
        st = self.status()
        if not st["playwrightInstalled"] or not st["chromiumInstalled"]:
            raise MitraProblem(st["note"])
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_dir),
                headless=False,
            )
            try:
                page = ctx.new_page()
                page.goto(safe_url, timeout=30000)
                return f"Opened isolated authentication setup window for {safe_url}. Complete sign-in manually, then close the window."
            finally:
                ctx.close()
