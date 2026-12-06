import pytest

from overlay.ingest.parsers.statutory_articles import ALESP, FEDERAL


@pytest.mark.parametrize(("paragraph", "federal", "alesp"), [
    ("Art. l0. Texto.", "10", None),
    ("Artigo. 2º Texto.", "2", None),
    ("Artigo 2.º-A Texto.", "2", "2-A"),
    ("ART. 1O Texto.", None, "1"),
    ("Art. 1.000-A-B. Texto.", "1000-A-B", "1000-A-B"),
    ("Art. 1234.567. Texto.", None, "1234567"),
    ("Art. 1.25 Texto.", None, None),
    ("Art. 227 da Constituição", None, None),
    ("§ 1º Texto.", None, None),
    ("IV – Texto.", None, None),
    ("a) Texto.", None, None),
])
def test_source_article_boundaries(paragraph, federal, alesp):
    assert FEDERAL.match_article_start(paragraph) == federal
    assert ALESP.match_article_start(paragraph) == alesp


@pytest.mark.parametrize("grammar", [FEDERAL, ALESP])
def test_quoted_amendment_requires_explicit_fallback(grammar):
    text = "“Art. 2º-A Texto."
    assert grammar.match_article_start(text) is None
    assert grammar.match_article_start(text, allow_quoted=True) == "2-A"


@pytest.mark.parametrize(("grammar", "expected"), [
    (FEDERAL, "PARTE GERAL > LIVRO I > CAPÍTULO II"),
    (ALESP, "LIVRO I > CAPÍTULO II"),
])
def test_source_heading_hierarchy(grammar, expected):
    from overlay.ingest.parsers.statutory_articles import classify_heading, start_article

    headings = []
    for title in ["PREÂMBULO", "PARTE GERAL", "LIVRO I", "CAPÍTULO I", "CAPÍTULO II"]:
        grammar.push_heading(headings, title, classify_heading(title))
    assert start_article("2", "Art. 2º Texto.", headings)["title_path"] == expected
