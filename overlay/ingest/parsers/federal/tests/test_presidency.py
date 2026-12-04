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
