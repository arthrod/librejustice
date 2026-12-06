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


@pytest.mark.parametrize(("paragraph", "expected"), [
    ("Art. 1 ° O decreto.", "1"),
    ("Art. 1 ° - Fica aprovado.", "1"),
    ("Art. - 1° E declarado.", "1"),
    ("Art. 18 . Compete ao Conselho.", "18"),
    ("Art. 16 .Os Ministros.", "16"),
    ("Art. 8º revogam-se as disposições em contrário.", "8"),
    ("Art. 4º 0 compromisso será firmado.", "4"),
    ("Art. 2° 0s Efetivos serão fixados.", "2"),
    ("ARTIGO XIII", "XIII"),
    ("ARTIGOXI", "XI"),
    ("Artigo 2: --------------------", "2"),
    ("Artigo 1 --------------------", "1"),
])
def test_published_article_markers_preserve_source_spelling(paragraph, expected):
    from overlay.ingest.parsers.federal.official_sources import extract_articles_from_html

    _, articles = extract_articles_from_html(f"<p>{paragraph}</p><p>Corpo da norma.</p>")
    assert [(a["number"], a["text"]) for a in articles] == [(expected, paragraph + "\nCorpo da norma.")]


@pytest.mark.parametrize("line", [
    "ARTIGO XIII da convenção", "ARTIGO CIVIL", "Art. 18 .25 inválido",
    "Art. 2 ° da lei", "Art. 2° 01234", "Art. 2° o presidente da sessão",
])
def test_prose_references_do_not_create_statutory_articles(line):
    from overlay.ingest.parsers.federal.official_sources import extract_articles_from_html

    _, articles = extract_articles_from_html(f"<p>{line}</p>")
    assert articles == []


def test_skipped_treaty_article_is_a_gap_even_with_an_unnumbered_heading_and_body():
    from overlay.ingest.parsers.federal import official_sources as sources

    html = "<p>Art. 1° Aprova o tratado.</p><p>ARTIGO III</p><p>ARTIGO</p><p>Texto</p><p>ARTIGO V</p>"
    text, articles = sources.extract_articles_from_html(html)
    assert {"reason": "incomplete_roman_article_sequence", "before": "III", "after": "V"} in (
        sources._publication_gaps(html, text, articles)
    )


def test_roman_sequence_can_restart_in_another_instrument():
    from overlay.ingest.parsers.federal import official_sources as sources

    html = "<p>Art. 1° Aprova o tratado.</p><p>ARTIGO I</p><p>ARTIGO II</p><p>ARTIGO I</p>"
    text, articles = sources.extract_articles_from_html(html)
    assert not sources._publication_gaps(html, text, articles)


@pytest.mark.parametrize(("after", "has_gap"), [("39", True), ("38", False)])
def test_missing_numeric_heading_requires_an_unnumbered_marker_within_a_skip(after, has_gap):
    from overlay.ingest.parsers.federal import official_sources as sources

    html = f"<p>Art. 37. Disposição.</p><p>Art. As praças serão distribuídas.</p><p>Art. {after}. Vigência.</p>"
    text, articles = sources.extract_articles_from_html(html)
    assert [a["number"] for a in articles] == ["37", after]
    assert "Art. As praças" in text
    assert bool(sources._publication_gaps(html, text, articles)) == has_gap


@pytest.mark.parametrize(("end", "expected"), [
    (" .", "1988-05-02"), (" . com exceção do artigo anterior.", None),
])
def test_commencement_accepts_print_spacing_without_ignoring_qualifications(end, expected):
    from overlay.ingest.parsers.federal.official_sources import _act_commencement

    articles = [{"text": "Art. 2º Esta Lei entra em vigor na data de sua publicação" + end}]
    assert _act_commencement(articles, "1988-05-02", "lei") == expected


@pytest.mark.parametrize(("opening", "closing", "numbers"), [
    ('"', '"', ["1", "2"]), ("“", '"', ["1", "2"]), ('"', "", ["1", "7", "2"])
])
def test_only_closed_amendment_block_belongs_to_introducing_article(opening, closing, numbers):
    from overlay.ingest.parsers.federal.official_sources import extract_articles_from_html

    lines = ["Art. 1° Passa a vigorar com a seguinte redação:",
             opening + "Art. 5° Primeira mudança.", 'Art. 7° Outra mudança.' + closing,
             "Art. 2° Este Decreto entra em vigor hoje."]
    text, articles = extract_articles_from_html("".join(f"<p>{line}</p>" for line in lines))
    assert [row["number"] for row in articles] == numbers
    assert all(line in text for line in lines)
    if closing:
        assert lines[2] in articles[0]["text"]
