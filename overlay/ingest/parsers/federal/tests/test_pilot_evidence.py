import base64
import hashlib
import json

import pytest

from overlay.ingest.parsers.federal.pilot_evidence import apply_annex_evidence, verify_annotations


def document():
    return {"id": "pilot-act", "date": "2018-08-14", "text": "Art. 1º Texto.",
            "articles": [{"number": "1", "text": "Art. 1º Texto.", "history": "unavailable"}],
            "capture": {"sha256": "c" * 64}, "availability": "full_text"}


def receipt():
    return {"id": "pilot-act", "publication_sha256": "c" * 64, "assets": [],
            "gaps": [], "status": "complete"}


def blob(root, data):
    sha = hashlib.sha256(data).hexdigest()
    rel = f"blobs/{sha[:2]}/{sha}"
    (root/rel).parent.mkdir(parents=True, exist_ok=True)
    (root/rel).write_bytes(data)
    return {"capture_path": rel, "sha256": sha, "bytes": len(data)}


def test_clean_receipt_cannot_clear_new_parser_gaps(tmp_path):
    doc = document()
    doc["publication_gaps"] = [{"reason": "new_guard"}, {"reason": "unverified_attachment", "role": "img"}]
    apply_annex_evidence(doc, receipt(), tmp_path)
    assert doc["availability"] == "metadata_only"
    assert len(doc["publication_gaps"]) == 2


def test_unreviewed_ocr_preserves_the_gap_and_cannot_become_article(tmp_path):
    original = b"%PDF-1.4 fake attachment"
    url = "http://www.planalto.gov.br/ccivil_03/example.pdf"
    sha1 = base64.b32encode(hashlib.sha1(original).digest()).decode()
    mime = "application/pdf"
    ts = "20250101000000"
    part = {**blob(tmp_path, original), "source_url": url, "timestamp": ts,
            "media_type": mime, "archive_sha1_base32": sha1,
            "catalogue": blob(tmp_path, json.dumps([[ts, url, mime, sha1]]).encode())}
    part["unreviewed_ocr"] = {"source_sha256": part["sha256"], "source_url": url,
                              "transcription": blob(tmp_path, "[Página 1]\nAlheio".encode())}
    record = {**receipt(), "presidency": {"id": "pilot-act", "assets": [part], "sources": []},
              "status": "unresolved", "gaps": [{"reason": "publisher_placeholder"}]}
    doc = document()
    evidence = apply_annex_evidence(doc, record, tmp_path)
    assert evidence["unreviewed_ocr_source_sha256"] == [part["sha256"]]
    assert doc["availability"] == "metadata_only"
    assert len(doc["articles"]) == 1 and "Alheio" not in doc["text"]
    part["unreviewed_ocr"]["source_sha256"] = "f" * 64
    with pytest.raises(ValueError, match="OCR"):
        apply_annex_evidence(document(), record, tmp_path)


@pytest.mark.parametrize("alter", ["identity", "digest", "traversal", "corrupt"])
def test_rejects_wrong_parent_or_blob(tmp_path, alter):
    asset = {**blob(tmp_path, b"bad"), "source_url": "https://www.gov.br/example", "role": "linked_annex"}
    record = {**receipt(), "assets": [asset]}
    if alter == "identity":
        record["id"] = "another-act"
    elif alter == "digest":
        record["publication_sha256"] = "a" * 64
    elif alter == "traversal":
        asset["capture_path"] = "../outside"
    else:
        (tmp_path / asset["capture_path"]).write_bytes(b"xyz")
    with pytest.raises(ValueError):
        apply_annex_evidence(document(), record, tmp_path)


def test_annotations_exclude_struck_and_detect_lost_publisher_note():
    body = "<html><p>Art. 1º Texto. (Redação dada pela Lei 90)</p><del>(Revogado pela Lei 4)</del></html>"
    doc = document()
    result = verify_annotations(doc, body)
    assert result["visible_annotation_markers"] == 1
    assert result["retained_annotation_markers"] == 0


def test_unjustified_article_version_is_rejected():
    doc = document()
    doc["articles"][0].update(history="verified", versions=[{"status": "in_force"}])
    with pytest.raises(ValueError, match="version"):
        verify_annotations(doc, "<p>Art. 1º Texto.</p>")


def test_same_role_attachment_must_match_parent_reference(tmp_path):
    doc = document()
    doc["source_url"] = "https://www2.camara.leg.br/parent.html"
    doc["publication_gaps"] = [{"reason": "unverified_attachment", "role": "linked_annex"}]
    asset = {**blob(tmp_path, b"%PDF-1.4"), "role": "linked_annex",
             "source_url": "https://www2.camara.leg.br/different.pdf",
             "transcriptions": [blob(tmp_path, b"reviewed")]}
    record = {**receipt(), "assets": [asset]}
    html = '<a href="/actual.pdf">Anexo</a>'
    apply_annex_evidence(doc, record, tmp_path, html)
    assert doc["availability"] == "metadata_only"
    assert doc["publication_gaps"] == [{"reason": "unverified_attachment", "role": "linked_annex"}]


def test_byte_matched_embedded_image_can_close_specific_gap(tmp_path):
    doc = document()
    doc["source_url"] = "https://legis.senado.leg.br/norma/1/publicacao/2"
    doc["publication_gaps"] = [{"reason": "unverified_attachment", "role": "img"}]
    raw = b"reviewed image"
    asset = {**blob(tmp_path, raw), "role": "img", "source_url": doc["source_url"] + "#embedded-1",
             "transcriptions": [blob(tmp_path, b"reviewed passage")]}
    html = '<img src="data:image/png;base64,' + base64.b64encode(raw).decode() + '">'
    apply_annex_evidence(doc, {**receipt(), "assets": [asset]}, tmp_path, html)
    assert doc["availability"] == "full_text" and len(doc["articles"]) == 2


def test_cannot_drop_verified_commencement_targets():
    doc = document()
    clause = ("Art. 65. Esta Lei entra em vigor: I-A - dia 1º de agosto de 2021, quanto aos arts. 1 e 2; "
              "(Inciso acrescido pela Lei nº 14.010, de 10/6/2020)")
    with pytest.raises(ValueError, match="version"):
        verify_annotations(doc, f"<p>{doc['text']}</p><p>{clause}</p>")


def test_romans_and_exact_edition_reference_controls(tmp_path):
    doc = document()
    doc["publication_gaps"] = [{"reason": "incomplete_roman_article_sequence"}]
    apply_annex_evidence(doc, receipt(), tmp_path)
    assert doc["availability"] == "metadata_only"
    assert doc["publication_gaps"][0]["reason"] == "incomplete_roman_article_sequence"


def test_xml_binds_each_nested_annotation_and_decisive_index():
    xml = (b"<DetalheDocumento><documentos><documento><publicacoes><publicacao><tipo>PUB</tipo>"
           b"<data>12/08/1989</data></publicacao></publicacoes><vides><vide><comentario>Other</comentario>"
           b"<itens><item>A</item><item>B</item></itens></vide></vides></documento></documentos></DetalheDocumento>")
    doc = document()
    doc.update(fetched_at="2026-01-01", status="unknown", publication_date="1989-08-12",
               act_history=[{"comentario": "Other", "itens": {"item": ["A", "B"]}}],
               status_evidence={"sha256": hashlib.sha256(xml).hexdigest(), "vide_indexes": [],
                                "publications": [{"tipo": "PUB", "data": "12/08/1989"}]})
    html = "<p>Art. 1º Texto.</p>"
    assert verify_annotations(doc, html, xml)["xml_vides"] == 1
    doc["status_evidence"]["vide_indexes"] = [0]
    with pytest.raises(ValueError, match="status annotations"):
        verify_annotations(doc, html, xml)
    doc["status_evidence"]["vide_indexes"] = []
    doc["act_history"][0]["itens"]["item"] = ["B", "A"]
    with pytest.raises(ValueError, match="XML annotation"):
        verify_annotations(doc, html, xml)


def test_annotation_dated_interval_and_full_note_are_bound_to_source():
    doc = document()
    clause = ("Art. 65. Esta Lei entra em vigor: I-A - dia 1º de agosto de 2021, quanto aos arts. 1 e 2; "
              "(Inciso acrescido pela Lei nº 14.010, de 10/6/2020)")
    base = {"text": doc["text"], "amended_by": "Lei nº 14.010, de 10/6/2020", "evidence": "commencement_clause"}
    doc["articles"][0].update(history="verified", versions=[
        {**base, "status": "not_yet_in_force", "effective_from": doc["date"], "effective_to": "2021-07-31"},
        {**base, "status": "in_force", "effective_from": "2021-08-01", "effective_to": None},
    ])
    html = f"<p>{doc['text']}</p><p>{clause}</p>"
    assert verify_annotations(doc, html)["versioned_articles"] == ["1"]
    doc["articles"][0]["versions"][0]["amended_by"] = "Lei"
    with pytest.raises(ValueError, match="citation"):
        verify_annotations(doc, html)


def test_xml_supplied_without_annotation_evidence_is_rejected():
    xml = b"<DetalheDocumento><documentos><documento><vides/></documento></documentos></DetalheDocumento>"
    with pytest.raises(ValueError, match="annotation XML"):
        verify_annotations(document(), "<p>Art. 1 Texto.</p>", xml)


def test_missing_act_wide_commencement_is_rejected():
    raw = b"<DetalheDocumento><documentos><documento><publicacoes><publicacao><tipo>PUB</tipo><data>01/01/1988</data></publicacao></publicacoes></documento></documentos></DetalheDocumento>"
    doc = document()
    doc["text"] = "Art. 1º Este Decreto entra em vigor na data de sua publicação."
    doc["articles"][0]["text"] = doc["text"]
    doc.update(doc_type="decreto", status="unknown", fetched_at="2026-01-01",
               act_history=[], status_evidence={"sha256": hashlib.sha256(raw).hexdigest(),
                   "publications": [{"tipo": "PUB", "data": "01/01/1988"}], "vide_indexes": []})
    html = f"<p>{doc['text']}</p>"
    with pytest.raises(ValueError, match="Commencement date"):
        verify_annotations(doc, html, raw)
    doc["commencement_date"] = "1988-01-01"
    assert verify_annotations(doc, html, raw)["commencement_date"] == "1988-01-01"


def test_historical_alternate_edition_does_not_inherit_xml_status():
    xml = b"<Detalle><documento><vides><vide/></vides></documento></Detalle>"
    doc = document()
    assert verify_annotations(doc, "<p>text</p>", xml, primary=False)["xml_status_checked"] is False
    doc["status"] = "in_force"
    with pytest.raises(ValueError, match="without publisher evidence"):
        verify_annotations(doc, "<p>text</p>", xml, primary=False)


@pytest.mark.parametrize(("target", "heading", "expected"), [
    ("conforme indicado no Anexo II", "ANEXO II", "full_text"),
    ("conforme indicado no Anexo I", "ANEXO II", "metadata_only"),
    ("segundo especificado no Anexo III", "ANEXO II", "metadata_only"),
    ("conforme indicado no Anexo II", "ANEXO III", "metadata_only"),
    ("Anexo II da Lei 2000", "ANEXO II", "metadata_only"),
])
def test_only_a_numbered_reviewed_heading_closes_its_own_annex_reference(
    tmp_path, monkeypatch, target, heading, expected
):
    from overlay.ingest.parsers.federal import pilot_evidence

    doc = document()
    doc["publication_gaps"] = [{"reason": "referenced_annex_absent_after_signature", "label": target}]
    asset = {**blob(tmp_path, b"%PDF-1.4"), "role": "gazette_annex", "label": "Anexo II a este Decreto",
             "source_url": "https://www.gov.br/gazette.pdf",
             "transcriptions": [blob(tmp_path, f"Orgao 123\n{heading}     Credito\nABC 5.000\n".encode())]}
    entry = {"parent_sha256": doc["capture"]["sha256"], "sha256": asset["sha256"],
             "source_url": asset["source_url"], "regions": [{"label": asset["label"]}]}
    monkeypatch.setattr(pilot_evidence, "_registry", lambda: {doc["id"]: entry})
    apply_annex_evidence(doc, {**receipt(), "assets": [asset]}, tmp_path)
    assert doc["availability"] == expected
