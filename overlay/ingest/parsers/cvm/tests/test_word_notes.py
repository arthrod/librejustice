import io
from zipfile import ZipFile

import pytest

from overlay.ingest.core import IncompleteInventoryError
from overlay.ingest.parsers.cvm.cvm_sources import extract_text_from_docx_bytes


def document(kind, target):
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    buf = io.BytesIO()
    with ZipFile(buf, "w") as archive:
        anchor = f'<w:{kind}Reference w:id="{target}"/>'
        archive.writestr("word/document.xml", f'<w:document {ns}><w:p><w:r><w:t>Art. 1.</w:t>{anchor}</w:r><w:del>{anchor}</w:del></w:p></w:document>')
        archive.writestr(f"word/{kind}s.xml", f'<w:{kind}s {ns}><w:{kind} w:id="1"><w:p><w:r><w:t>Três</w:t></w:r></w:p><w:p><w:r><w:t>anos.</w:t></w:r></w:p></w:{kind}></w:{kind}s>')
    return buf.getvalue()


@pytest.mark.parametrize(("kind", "label"), [("footnote", "nota de rodapé"), ("endnote", "nota de fim")])
def test_referenced_note_stays_with_article(kind, label):
    assert extract_text_from_docx_bytes(document(kind, 1)) == f"Art. 1. [{label} 1: Três anos.]"


def test_missing_note_is_reported():
    with pytest.raises(IncompleteInventoryError, match="footnote reference 2"):
        extract_text_from_docx_bytes(document("footnote", 2))


def test_archive_audit_requires_note_in_published_text(tmp_path):
    from overlay.ingest.parsers.cvm.annexes import primary_gaps

    source = tmp_path / "act.docx"
    data = document("footnote", 1)
    source.write_bytes(data)
    assert primary_gaps(source, "Art. 1.")[0]["reason"] == "word_note_text_requires_reconciliation"
    assert primary_gaps(source, extract_text_from_docx_bytes(data)) == []


@pytest.mark.parametrize(("markers", "archived"), [
    (["true"], True), (["off"], False), (["1", "false"], False), ([], False)
])
def test_historical_note_requires_every_reference_to_be_struck(markers, archived):
    from xml.etree import ElementTree
    from overlay.ingest.parsers.cvm.historical_notes import WORD, struck_notes

    body = ElementTree.Element(WORD + "document")
    for marker in markers:
        run = ElementTree.SubElement(body, WORD + "r")
        properties = ElementTree.SubElement(run, WORD + "rPr")
        ElementTree.SubElement(properties, WORD + "strike", {WORD + "val": marker})
        ElementTree.SubElement(run, WORD + "footnoteReference", {WORD + "id": "1"})
    note = ElementTree.Element(WORD + "footnote", {WORD + "id": "1"})
    ElementTree.SubElement(note, WORD + "t").text = "Texto histórico"
    results = struck_notes(body, [note], "footnote")
    assert bool(results) == archived
    if archived:
        assert "Texto histórico" in results["1"]["source_xml"]
