"""Exercise a hydrated BR reader with law texts and no indexed decisions.

Run with uv run --with playwright python overlay/verification/first_law_search.py URL
against a candidate containing Lei 8.078/1990. Install Playwright Chromium first.
"""

from __future__ import annotations

import argparse
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

QUESTION = "Posso devolver um produto comprado pela internet?"


def verify(base_url: str, channel: str | None = None) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        page = browser.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.goto(base_url.rstrip("/") + "/", wait_until="networkidle")
        stats = page.request.get(base_url.rstrip("/") + "/internal/corpus-stats")
        assert stats.ok and stats.json()["decisionsCount"] == 0, "requires an empty decision index"
        field = page.get_by_role("textbox", name="Palavras-chave ou pergunta")
        field.fill(QUESTION)
        field.press("Enter")
        page.wait_for_url(lambda url: "search" in urlsplit(url).path)
        target = urlsplit(page.url)
        assert target.path.endswith("/br/norm-search"), f"first submission routed to {target.path}"
        assert parse_qs(target.query).get("q") == [QUESTION]
        expect(page.locator('a[href*="/norm/br/"]').first).to_be_visible(timeout=60_000)
        page.goto(base_url.rstrip("/") + "/", wait_until="networkidle")
        page.get_by_role("button", name="Escopo da busca").click()
        expect(page.get_by_role("button", name="Decisões", exact=True)).to_have_count(0)
        page.get_by_role("button", name="Escopo da busca").click()
        page.get_by_role("button", name="Menu do site").click()
        expect(page.get_by_role("link", name="Decisões", exact=True)).to_have_count(0)
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--channel", help="installed Chromium browser channel, for example chrome")
    args = parser.parse_args()
    verify(args.url, args.channel)
