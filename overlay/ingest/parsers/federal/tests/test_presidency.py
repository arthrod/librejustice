import base64
import hashlib
import json

import pytest

from overlay.ingest.parsers.federal import presidency


def test_presidency_replay_checks_original_archive_checksum(tmp_path, monkeypatch):
    url = "https://www.planalto.gov.br/ccivil_03/decreto/1980-1989/anexo/publication.pdf"
    payload = b"%PDF-1.6 original publication"
    key = base64.b32encode(hashlib.sha1(payload).digest()).decode()
    index = json.dumps([["timestamp", "original", "mimetype", "digest"], ["20250401153026", url, "application/pdf", key]]).encode()
    monkeypatch.setattr(presidency, "read", lambda path: index if "cdx/search" in path else payload)
    raw, record = presidency.archived(url, tmp_path, "application/pdf")
    assert raw == payload
    assert (tmp_path / record["catalogue"]["capture_path"]).read_bytes() == index
    assert record["source_url"] == url
    monkeypatch.setattr(presidency, "read", lambda path: index if "cdx/search" in path else payload+b"changed")
    with pytest.raises(ValueError, match="checksum mismatch"):
        presidency.archived(url, tmp_path, "application/pdf")


def test_other_decrees_annex_cannot_be_attributed_to_requested_act(tmp_path, monkeypatch):
    raw = b'<h1>DECRETO N<sup>o</sup> 96.062, DE 20 DE MAIO DE 1988.</h1><a href="anexo/test.pdf">Download</a>'
    monkeypatch.setattr(presidency, "archived", lambda *args: (raw, {"sha256": "parent"}))
    row = presidency.collect("urn:lex:br:federal:decreto:1988-05-20;96061", tmp_path)
    assert not row["assets"]
    assert "heading" in row["errors"][0]["reason"]


def test_trade_preferences_retain_country_scope_expiry_and_separate_rectification():
    from pathlib import Path
    reviewed = Path(__file__).resolve().parents[1] / "reviewed"
    tariffs = (reviewed / "95718-tarifas.tsv").read_text()
    rows = [line.split(" | ") for line in tariffs.splitlines() if line.count(" | ") == 4
            and line[:1].isdigit()]
    assert len(rows) == 16
    assert all(fields[4].endswith("31/XII/1988.") for fields in rows)
    assert {fields[3] for fields in rows if fields[0] == "84.52.1.03"} == {"BR LI 96", "ME LI 67"}
    before, after = (reviewed / "95718-retificacao.txt").read_text().split("Leia-se:")
    assert "BR | LI | |" in before
    assert "BR | LI | 96 |" in after
    assert all("ME | LI | 67 |" in text for text in [before, after])


def test_embedded_originals_keep_print_order_and_exclude_government_crest():
    page = "https://www.planalto.gov.br/ccivil_03/decreto/1980-1989/d96035.htm"
    raw = b'<img src="../../DNN/Brastra.gif"><img src="D960351.gif"><img src="D960352.gif">'
    assert list(presidency.publication_assets(raw, page).items()) == [
        (page.replace("d96035.htm", name), "image/gif") for name in ("D960351.gif", "D960352.gif")
    ]
