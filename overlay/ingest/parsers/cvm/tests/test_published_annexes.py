import hashlib

import pytest

from overlay.ingest.parsers.cvm.published_annexes import append_published_pieces


def test_dated_source_piece_preserves_pdf_layout_and_link(tmp_path):
    source = b"   Tabela de valores\n1   100\n\f"
    (tmp_path / "source.txt").write_bytes(source)
    doc = dict(id="act", source_url="https://example.gov/act", articles=[],
               fetched_at="2026-12-02T13:00:00+00:00", text="Texto principal")
    asset = dict(uid="act", publisher_page=doc["source_url"], publisher_page_sha256="wrapper",
                 filename="source.pdf", url="https://example.gov/annex.pdf", sha256="pdf",
                 text_sha256=hashlib.sha256(source).hexdigest(), label="Tabela",
                 capture_time="2026-12-03T15:00:00+00:00")
    receipt = dict(assets=[asset], publisher_page_sha256="different")
    append_published_pieces(doc, receipt, tmp_path)
    assert doc["articles"] == []
    receipt["publisher_page_sha256"] = "wrapper"
    for _ in range(2):
        append_published_pieces(doc, receipt, tmp_path)
    piece, = doc["articles"]
    assert piece["text"].encode() == source
    assert piece["versions"][0]["effective_from"] == "2026-12-03"
    assert piece["versions"][0]["status"] == "unknown"
    assert doc["text"] == "Texto principal"
    assert doc["last_source_observation"] == asset["capture_time"]
    assert doc["fetched_at"] == "2026-12-02T13:00:00+00:00"
    (tmp_path / "source.txt").write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="Changed CVM annex"):
        append_published_pieces(doc, receipt, tmp_path)
