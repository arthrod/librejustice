from pathlib import Path
import gzip
import re

import pytest

from overlay.ingest.parsers.sp_estadual.alesp import parse_act_html

RAW = Path(__file__).parents[4] / "fixtures/raw/sp_estadual"


def parse(html):
    return parse_act_html(html, {}, discover_siblings=False)


def test_article_and_paragraph_revocations_are_distinct():
    doc = parse((RAW / "eval-6374.html").read_bytes())
    by_number = {a["number"]: a for a in doc["articles"]}
    assert by_number["19"].get("status") != "revoked"  # the repeal itself was struck
    assert by_number["29"].get("status") == "revoked"
    assert by_number["2"].get("status") != "revoked"


def test_signed_annexes_keep_italic_contract_fields_outside_last_statutory_article():
    # Official decree 65.846/2021, both annexes carry a parenthesized process-number field.
    doc = parse(gzip.decompress((RAW / "s2/decreto-65846.html.gz").read_bytes()))
    by_number = {a["number"]: a for a in doc["articles"]}
    for label in ("ANEXO I", "ANEXO II"):
        assert label in by_number, "annex after the governor's signature was discarded"
        assert "(PROCESSO Nº _________/ _________/ _________)" in by_number[label]["text"].upper()


def test_adjacent_table_cells_remain_distinct():
    # Official Ato do Presidente 115/2024, final member of the parliamentary group.
    doc = parse(gzip.decompress((RAW / "s2/ato-115.html.gz").read_bytes()))
    assert re.search(r"22\s+Vitão do Cachorrão\s+REPUBLICANOS\s+Apoiador", doc["text"])


@pytest.mark.parametrize(("opening", "closing"), [
    ('<span style="text-decoration:underline line-through">', '</span>'),
    ('<span class="msoDel">', '</span>'),
    ('<strike>', ''),  # the paragraph end closes this malformed inline deletion
])
def test_equivalent_deletion_markup_keeps_only_the_replacement(opening, closing):
    # Change only the deletion markup around real LC 863/1999 wording.
    src = (RAW / "lc863_1999_versioned.html").read_text()
    start = src.index("<s>")
    end = src.index("</s>", start)
    src = src[:start] + opening + src[start+3:end] + closing + src[end+4:]
    src = src.replace("</head>", "<style>span.msoDel {text-decoration:line-through}</style></head>")
    expected = parse((RAW / "lc863_1999_versioned.html").read_bytes())
    assert parse(src)["articles"] == expected["articles"]


def test_unclosed_document_wide_strike_cannot_hide_payroll_annexes_in_a_full_record():
    from overlay.ingest.core.runner import IncompleteInventoryError

    capture = gzip.decompress((RAW / "s2/lc-1193.html.gz").read_bytes())
    assert b"ANEXO II" in capture
    with pytest.raises(IncompleteInventoryError, match="unclosed deletion"):
        parse(capture)


def test_del_can_wrap_several_old_paragraphs_without_hiding_following_law():
    src = (RAW / "lc863_1999_versioned.html").read_text()
    before = src.index("<s>")
    start = src.rindex("<p>", 0, before)
    end = src.index("</p>", before) + len("</p>")
    old = src[start:end]
    modified = src[:start] + "<del>" + old.replace("<s>", "").replace("</s>", "") + "</del>" + src[end:]
    assert parse(modified)["articles"] == parse(src)["articles"]


def test_revocation_observations_do_not_backdate_or_swallow_surviving_paragraphs():
    from overlay.ingest.parsers.sp_estadual.alesp import resolve_article_at

    doc = parse_act_html(
        "<html><body><p>Artigo 1º - Revogado.</p><p>§ 1º - Texto vigente.</p>"
        "<p>Artigo 2º - (Revogado pela Lei nº 20.)</p></body></html>",
        {}, fetched_at="2025-06-01T12:00:00Z", discover_siblings=False,
    )
    assert doc["articles"][0].get("status") != "revoked"
    assert resolve_article_at(doc, "2", "2025-06-01")["status"] == "revoked"
    assert resolve_article_at(doc, "2", "2025-05-31")["status"] == "unknown"


def test_normalizer_and_article_search_agree_on_current_text():
    from hashlib import sha256
    from overlay.ingest.parsers.sp_estadual.normalize import normalize

    raw = b"""<html><body><a href="/norma/12">Ficha informativa</a><h1>ATO 21</h1>
    <p><s>Artigo 1o - Redacao antiga.</s></p><p>Artigo 1o - A assembleia estabelece
    regras para preservar os direitos de todos os moradores.</p></body></html>"""
    base = dict(id="urn:jl:test", id_norma="12", number="21", doc_type="ato",
                date="2026-02-01", text="Designação.", status="unknown")
    result = normalize(base, raw, "https://www.al.sp.gov.br/test", sha256(raw).hexdigest(), "2026-02-02")
    assert "antiga" not in result["text"]
    assert all("antiga" not in article["text"] for article in result["articles"])


def test_official_fixture_hashes_are_replayable():
    import hashlib
    import json

    for receipt in json.loads((RAW / "s2/captures.json").read_text()):
        raw = gzip.decompress((RAW / "s2" / receipt["file"]).read_bytes())
        assert hashlib.sha256(raw).hexdigest() == receipt["sha256"]


@pytest.mark.parametrize(("css", "deleted"), [
    ("@media print { .old { text-decoration:line-through } }", False),
    ("/* Senate printer stylesheet */ .old { text-decoration:line-through }", True),
])
def test_stylesheet_comments_and_conditional_print_rules(css, deleted):
    doc = parse("<html><head><style>" + css + "</style></head><body>"
                '<p class="old">Artigo 1º - Texto anterior.</p>'
                "<p>Artigo 2º - Esta lei entra em vigor.</p></body></html>")
    assert ("1" not in {a["number"] for a in doc["articles"]}) is deleted


def test_annex_heading_alone_does_not_establish_an_operative_act():
    doc = parse("<html><body><h1>LEI 1</h1><p>ANEXO I</p><p>Sem dispositivo.</p></body></html>")
    assert doc["availability"] == "metadata_only"


def test_an_ambiguous_new_capture_keeps_the_prior_observation(monkeypatch):
    from overlay.ingest.parsers.sp_estadual import normalize

    original = {"availability": "full_text", "text": "Texto original", "articles": [],
                "capture": {"sha256": "a" * 64, "role": "original_text"}, "fetched_at": "2025-01-01"}
    candidate = {"availability": "metadata_only", "official_body_capture": {"sha256": "b" * 64}}
    reason = "unclosed deletion obscures remaining ALESP text"
    monkeypatch.setattr(normalize, "recover_capture", lambda *args, **kw: (candidate, reason))
    row, state = normalize.recover(None, None, original)
    assert state == "previously_verified"
    assert row["text"] == original["text"] and row["fetched_at"] == original["fetched_at"]
    assert row["pending_capture_review"] == {"reason": reason, **candidate["official_body_capture"]}
