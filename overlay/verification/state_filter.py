"""Run against an indexed São Paulo build with uv run --with playwright python."""
import sys
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


def verify(base):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.goto(base, wait_until="networkidle")
        picker = page.get_by_label("Estado da legislação")
        expect(picker).to_be_visible(timeout=5000)
        picker.select_option(label="São Paulo")
        field = page.get_by_role("textbox", name="Palavras-chave ou pergunta")
        field.fill("imposto")
        field.press("Enter")
        page.wait_for_url("**/br/norm-search?**")
        query = parse_qs(urlsplit(page.url).query)
        assert query["source"] == ["sp_estadual"] and query["q"] == ["imposto"], query
        expect(page.get_by_text("Assembleia Legislativa do Estado de São Paulo", exact=True).first).to_be_visible()
        browser.close()


if __name__ == "__main__":
    verify(sys.argv[1])
