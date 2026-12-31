"""Playwright web automation tool (with stdlib HTTP fallback if Chromium not downloaded)."""
from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
from typing import Any

from ..core import MitraProblem
from ..security_engine import detect_prompt_injection, validate_external_url


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validate every HTTP redirect target against SSRF policy (not just the first URL)."""

    def __init__(self, allow_local_dev: bool = False) -> None:
        self.allow_local_dev = allow_local_dev

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        validate_external_url(newurl, allow_local_dev=self.allow_local_dev)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _strip_html(raw: str) -> str:
    txt = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.IGNORECASE | re.DOTALL)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def web_search(query: str, max_results: int = 6) -> list[dict[str, str]]:
    """Search DuckDuckGo HTML (no API key required) using Playwright or stdlib fallback."""
    q = (query or "").strip()
    if not q:
        raise MitraProblem("Search query cannot be empty.")
    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(q)}"
    results: list[dict[str, str]] = []

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=15000)
            items = page.locator(".result__body")
            count = min(max_results, items.count())
            for i in range(count):
                body = items.nth(i)
                a = body.locator(".result__a").first
                title = (a.inner_text() or "").strip()
                href = (a.get_attribute("href") or "").strip()
                snip = ""
                if body.locator(".result__snippet").count():
                    snip = (body.locator(".result__snippet").first.inner_text() or "").strip()
                if title:
                    results.append({"title": title, "url": href, "snippet": snip})
            browser.close()
            if results:
                return results
    except Exception:
        pass

    # Clean stdlib fallback when Playwright Chromium binaries aren't installed yet
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 MITRA/6.0"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            page_html = resp.read().decode("utf-8", errors="replace")
        for m in re.finditer(
            r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            page_html,
            re.IGNORECASE | re.DOTALL,
        ):
            href = html.unescape(m.group(1))
            title = _strip_html(m.group(2))
            if title:
                results.append({"title": title, "url": href, "snippet": ""})
            if len(results) >= max_results:
                break
        if results:
            return results
    except Exception as exc:
        raise MitraProblem(f"Web search failed: {exc}")
    return results


def read_webpage(url: str, max_chars: int = 8000, headed: bool = False, allow_local_dev: bool = False) -> dict[str, Any]:
    u = validate_external_url(url, allow_local_dev=allow_local_dev)
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=not headed)
            page = browser.new_page()
            # Block unauthorized redirects/subresources pointing to private/loopback networks
            def _route_guard(route: Any) -> None:
                try:
                    validate_external_url(route.request.url, allow_local_dev=allow_local_dev, resolve_dns=False)
                    route.continue_()
                except Exception:
                    route.abort()

            page.route("**/*", _route_guard)
            page.goto(u, wait_until="domcontentloaded", timeout=20000)
            final_url = validate_external_url(page.url, allow_local_dev=allow_local_dev)
            title = page.title()
            text = (page.inner_text("body") or "").strip()[:max_chars]
            browser.close()
            warnings = detect_prompt_injection(text)
            return {"url": final_url, "title": title, "content": text, "untrusted": True, "injectionWarnings": warnings}
    except MitraProblem:
        raise
    except Exception:
        pass

    opener = urllib.request.build_opener(_SafeRedirectHandler(allow_local_dev=allow_local_dev))
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 MITRA/7.0"})
    with opener.open(req, timeout=15) as resp:
        final_url = validate_external_url(resp.geturl(), allow_local_dev=allow_local_dev)
        raw = resp.read().decode("utf-8", errors="replace")
    m_title = re.search(r"<title[^>]*>(.*?)</title>", raw, re.IGNORECASE | re.DOTALL)
    title = _strip_html(m_title.group(1)) if m_title else final_url
    clean_text = _strip_html(raw)[:max_chars]
    warnings = detect_prompt_injection(clean_text)
    return {"url": final_url, "title": title, "content": clean_text, "untrusted": True, "injectionWarnings": warnings}


def fill_and_submit_form(url: str, fields: dict[str, str], submit_selector: str = "", allow_local_dev: bool = False) -> str:
    """High-risk Playwright form filler (caller MUST obtain user approval before invoking)."""
    safe_url = validate_external_url(url, allow_local_dev=allow_local_dev)
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        page.goto(safe_url, wait_until="domcontentloaded", timeout=20000)
        for selector, val in (fields or {}).items():
            page.fill(selector, str(val))
        if submit_selector:
            page.click(submit_selector)
            page.wait_for_timeout(1500)
        title = page.title()
        browser.close()
        return f"Completed form action on '{title}'."
