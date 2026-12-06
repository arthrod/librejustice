"""Check SSR and hydrated Brazilian state filters using installed Chrome.

The default reader has São Paulo law. Use --empty for a reader without state
law, or repeat --state SOURCE NAME QUERY PUBLISHER for another served corpus.
"""
import argparse
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


SAO_PAULO = ("sp_estadual", "São Paulo", "imposto", "Assembleia Legislativa do Estado de São Paulo")


def check_options(page, states):
    picker = page.get_by_label("Estado da legislação")
    if not states:
        expect(picker).to_have_count(0)
        return
    expect(picker).to_be_visible()
    options = picker.locator("option")
    actual = [(option.get_attribute("value"), option.inner_text()) for option in options.all()]
    assert actual[0] == ("", "Todos"), actual
    assert sorted(actual[1:]) == sorted((source, name) for source, name, _, _ in states), actual


def check_searches(page, states):
    field = page.get_by_role("textbox", name="Palavras-chave ou pergunta")
    for source, name, term, publisher in states:
        picker = page.get_by_label("Estado da legislação")
        picker.select_option(label=name)
        scope = page.get_by_role("button", name="Escopo da busca")
        scope.click()
        page.get_by_role("button", name="Diretório", exact=True).click()
        expect(picker).to_have_count(0)
        scope.click()
        page.get_by_role("button", name="Normas", exact=True).click()
        expect(picker).to_have_value(source)
        field.fill(term)
        field.press("Enter")
        page.wait_for_url("**/br/norm-search?**")
        query = parse_qs(urlsplit(page.url).query)
        assert query.get("source") == [source] and query.get("q") == [term], query
        expect(page.get_by_text(publisher, exact=True).first).to_be_visible()
        page.locator('a[href*="/norm/br/"]').first.click()
        page.wait_for_url("**/norm/br/**")
        expect(page.locator("article").get_by_text(publisher, exact=True).first).to_be_visible()
        page.wait_for_function("window.__LJ_HYDRATED === true")
        document_start = page.evaluate("performance.timeOrigin")
        page.locator('header a[href="/br"]').first.click()
        expect(field).to_be_visible()
        check_options(page, states)
        assert page.evaluate("performance.timeOrigin") == document_start, "expected client navigation"


def verify(base, states=(SAO_PAULO,)):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        for javascript in (False, True):
            page = browser.new_page(locale="pt-BR", java_script_enabled=javascript)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(base, wait_until="networkidle")
            field = page.get_by_role("textbox", name="Palavras-chave ou pergunta")
            expect(field).to_be_visible()
            if javascript:
                page.wait_for_function("window.__LJ_HYDRATED === true")
            check_options(page, states)
            if javascript:
                check_searches(page, states)
            assert not errors, errors
            page.close()
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    corpus = parser.add_mutually_exclusive_group()
    corpus.add_argument("--empty", action="store_true")
    corpus.add_argument("--state", action="append", nargs=4, metavar=("SOURCE", "NAME", "QUERY", "PUBLISHER"))
    args = parser.parse_args()
    verify(args.url, [] if args.empty else args.state or [SAO_PAULO])
