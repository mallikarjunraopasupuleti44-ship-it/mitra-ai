"""Playwright web automation tool (with stdlib HTTP fallback if Chromium not downloaded)."""
from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
from typing import Any

from ..core import MitraProblem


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


def read_webpage(url: str, max_chars: int = 8000, headed: bool = False) -> dict[str, Any]:
    u = (url or "").strip()
    if not (u.startswith("http://") or u.startswith("https://")):
        raise MitraProblem("Only http:// and https:// URLs are allowed.")
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=not headed)
            page = browser.new_page()
            page.goto(u, wait_until="domcontentloaded", timeout=20000)
            title = page.title()
            text = (page.inner_text("body") or "").strip()
            browser.close()
            return {"url": u, "title": title, "content": text[:max_chars]}
    except Exception:
        pass

    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 MITRA/6.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    m_title = re.search(r"<title[^>]*>(.*?)</title>", raw, re.IGNORECASE | re.DOTALL)
    title = _strip_html(m_title.group(1)) if m_title else u
    return {"url": u, "title": title, "content": _strip_html(raw)[:max_chars]}


def fill_and_submit_form(url: str, fields: dict[str, str], submit_selector: str = "") -> str:
    """High-risk Playwright form filler (caller MUST obtain user approval before invoking)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=20000)
        for selector, val in (fields or {}).items():
            page.fill(selector, str(val))
        if submit_selector:
            page.click(submit_selector)
            page.wait_for_timeout(1500)
        title = page.title()
        browser.close()
        return f"Completed form action on '{title}'."
