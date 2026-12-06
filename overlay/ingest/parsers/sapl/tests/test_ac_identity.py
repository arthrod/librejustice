"""Offline evidence only. These tests never open an HTTP client."""
from pathlib import Path
import shutil
import pytest

from overlay.ingest.parsers.sapl.ac_identity import classify


ROW = {"id": 17, "tipo": 3, "numero": "1234", "ano": 1999, "data": "1999-03-04"}
LAW = [
    "LEI N. 1.234, DE 4 DE MARCO DE 1999",
    "O GOVERNADOR DO ESTADO DO ACRE faz saber que a Assembleia decreta e eu sanciono a seguinte Lei:",
    "Art. 1o Fica instituido o programa estadual de trabalho.",
    "Art. 2o Esta Lei entra em vigor na data de sua publicacao.",
    "Rio Branco, 4 de marco de 1999.",
    "Governador do Estado",
]


def assess(tmp_path, lines=LAW, **edits):
    if not shutil.which("textutil"):
        pytest.skip("macOS textutil needed to extract the synthetic RTF")
    path = tmp_path / "captured-blob"
    path.write_bytes(("{\\rtf1\\ansi " + "\\par\n".join(lines) + "}").encode())
    return classify(ROW | edits, path)


def test_identity_uses_document_heading_and_articles(tmp_path):
    result = assess(tmp_path)
    assert result["bucket"] == "full_text"
    assert "Fica instituido" in result["text"]
    assert result["evidence"]["date"] == ROW["data"]
    assert result["evidence"]["article_lines"] == [2, 3, 4]


@pytest.mark.parametrize("edit", [{"tipo": 2}, {"ano": 2001}, {"numero": "123"}, {"data": "1999-03-14"}])
def test_mismatched_source_never_promoted(tmp_path, edit):
    result = assess(tmp_path, **edit)
    assert result["bucket"] == "metadata_only"
    assert result["text"] == ""
    assert "identity" in result["reason"]


@pytest.mark.parametrize("lines", [
    ["ANEXO I"] + LAW,
    LAW[:2],
    LAW[:3],
    LAW[:2] + ["Art. 1o Aprova o anexo desta Lei."] + LAW[3:],
    LAW[:3] + [LAW[3].replace("2o", "3o")] + LAW[4:],
    ["PROJETO DE LEI"] + LAW,
    ["DIARIO OFICIAL"] + LAW,
])
def test_attachments_truncation_and_nonacts_remain_gaps(tmp_path, lines):
    result = assess(tmp_path, lines)
    assert result["bucket"] == "metadata_only"
    assert result["text"] == ""


def test_image_capture_is_not_transcribed(tmp_path):
    path = tmp_path / "official.doc"
    path.write_bytes(b"\xff\xd8\xff\xe0" + b"No guessed words")
    result = classify(ROW, path)
    assert (result["bucket"], result["kind"], result["text"]) == ("metadata_only", "image", "")


def test_actual_scan_has_facsimile_without_assumed_identity():
    path = Path(__file__).resolve().parents[4] / "fixtures/raw/sapl/ac/sample.pdf"
    result = classify(ROW, path)
    assert result["kind"] == "pdf"
    assert result["sha256"] == "875e4c66b330162c191721daa4d63ab89cf6338108fce030398290583a90e25d"
    assert result["bucket"] == "metadata_only"
    assert result["reason"] == "scan_without_reviewed_transcription"


def test_municipal_law_with_matching_number_and_date(tmp_path):
    local_law = LAW.copy()
    local_law[1] = "O PREFEITO DO MUNICIPIO DE RIO BRANCO, Estado do Acre, sanciona a seguinte lei:"
    assert assess(tmp_path, local_law)["bucket"] == "metadata_only"


def test_mention_of_capital_in_incomplete_article_is_not_a_closing(tmp_path):
    result = assess(tmp_path, LAW[:2] + ["Art. 1o O Estado cria em Rio Branco uma escola."])
    assert result["bucket"] == "metadata_only"


def test_pdf_with_image_retains_verified_heading_before_falling_back(tmp_path, monkeypatch):
    import overlay.ingest.parsers.sapl.ac_identity as identity
    path = tmp_path / "blob"
    path.write_bytes(b"%PDF-mocked-fixture")
    answers = {"pdftotext": "\n".join(LAW) + "\f", "pdfimages": "  1  0  image  100 100\n",
               "pdfdetach": "0 embedded files\n"}
    monkeypatch.setattr(identity, "_run", lambda command: answers[command[0]])
    result = identity.classify(ROW, path)
    assert result["bucket"] == "metadata_only"
    assert result["text"] == ""
    assert result["reason"] == "pdf_images_require_review"
    assert result["evidence"]["number"] == 1234


def test_pdf_embedded_attachment_is_not_lost(tmp_path, monkeypatch):
    import overlay.ingest.parsers.sapl.ac_identity as identity
    path = tmp_path / "blob"
    path.write_bytes(b"%PDF-mocked-fixture")
    answers = {"pdftotext": "\n".join(LAW) + "\f", "pdfimages": "",
               "pdfdetach": "1 embedded files\n1: anexo.xls\n"}
    monkeypatch.setattr(identity, "_run", lambda command: answers[command[0]])
    result = identity.classify(ROW, path)
    assert result["reason"] == "pdf_embedded_attachment"
    assert result["text"] == ""


def test_fallback_never_derives_publication_date_or_gazette_url():
    from overlay.ingest.parsers.sapl.ac_identity import fallback
    row = ROW | {"veiculo_publicacao": "D.O.E", "data_publicacao": None}
    evidence = fallback(row, {"status": "missing_url"})
    assert evidence == {"original": {"status": "no_verified_capture"},
                        "publication": {"vehicle": "D.O.E"}}
    assert fallback(ROW, {"status": "pending"})["publication"] == {}


def test_fallback_preserves_exact_explicit_publication_locator():
    from overlay.ingest.parsers.sapl.ac_identity import fallback
    row = ROW | {"veiculo_publicacao": "Diário Oficial", "data_publicacao": "1999-03-12",
                 "pagina_inicio_publicacao": 3, "pagina_fim_publicacao": 4}
    publication = fallback(row, {"status": "missing_url"})["publication"]
    assert publication == {"vehicle": "Diário Oficial", "date": "1999-03-12",
                           "first_page": 3, "last_page": 4}


def test_fallback_only_attests_matched_facsimile(tmp_path, monkeypatch):
    import overlay.ingest.parsers.sapl.ac_identity as identity
    path = tmp_path / "captured"
    path.write_bytes(b"%PDF-mocked-fixture")
    url = "https://sapl.al.ac.leg.br/media/sapl/public/normajuridica/1999/17/17.pdf"
    answers = {"pdftotext": "\n".join(LAW) + "\f", "pdfimages": "  1  0  image  100 100\n",
               "pdfdetach": "0 embedded files\n"}
    monkeypatch.setattr(identity, "_run", lambda command: answers[command[0]])
    for number, label in [("1234", "identity_verified_facsimile"), ("9999", "identity_mismatch")]:
        row = ROW | {"numero": number, "texto_integral": url}
        assessment = identity.classify(row, path)
        if number == "9999":
            assert assessment["reason"] == "mismatched_source_identity"
            assert assessment["evidence"]["format_gap"] == "pdf_images_require_review"
        record = assessment | {"status": "captured", "receipt": {"id": 17, "sha256": assessment["sha256"],
                                                                  "url": url}}
        original = identity.fallback(row, record)["original"]
        assert original["status"] == label
        assert ("url" in original) == (number == "1234")
        record["receipt"]["id"] = 1
        assert identity.fallback(row, record)["original"] == {"status": "no_verified_capture"}


def test_official_heading_can_omit_de_before_year(tmp_path):
    lines = [LAW[0].replace("MARCO DE 1999", "MARCO 1999")] + LAW[1:]
    assert assess(tmp_path, lines)["evidence"]["identity_verified"]


def test_external_table_reference_is_not_a_missing_annex_of_this_act(tmp_path):
    article = "Art. 1o O preco sera fixado conforme a tabela anexa a Instrucao Especial INCRA n. 1/72 e a Tabela Price."
    result = assess(tmp_path, LAW[:2] + [article] + LAW[3:])
    assert result["bucket"] == "full_text"
    assert "tabela anexa" in result["text"]
    result = assess(tmp_path, LAW[:2] + [article + " Aprova-se o anexo desta lei."] + LAW[3:])
    assert result["bucket"] == "metadata_only"


def test_reviewed_annex_bound_to_exact_original_and_official_row():
    import json
    import overlay.ingest.parsers.sapl.ac_identity as identity
    directory = Path(identity.__file__).with_name("ac_reviewed")
    receipt = next(v for v in json.loads((directory / "reviews.json").read_bytes()).values()
                   if v["inventory"]["id"] == 1513)
    record = {"sha256": next(k for k,v in json.loads((directory / "reviews.json").read_bytes()).items()
                            if v == receipt), "bucket": "metadata_only", "text": "", "evidence": {}}
    result = identity._reviewed(receipt["inventory"], record.copy())
    assert result["bucket"] == "full_text"
    assert "2.14.03.13.07.1.54" in result["text"]
    assert sum(receipt["review"]["budget_items_cruzeiros"]) == receipt["review"]["total_cruzeiros"]
    assert identity._reviewed(receipt["inventory"] | {"numero": "501"}, record) == record
    assert identity._reviewed(receipt["inventory"], record | {"sha256": "0" * 64})["text"] == ""


def test_explicitly_named_annexes_of_amended_act(tmp_path):
    lines = LAW[:1] + ["Altera as tabelas constantes dos Anexos IV e V da Lei n. 1.429, de 4 de janeiro de 1998."] + LAW[1:]
    assert assess(tmp_path, lines)["bucket"] == "full_text"
    lines[1] = lines[1].replace("1.429", "1.234")
    assert assess(tmp_path, lines)["bucket"] == "metadata_only"


def test_other_state_issuer_cannot_borrow_acre_from_subject(tmp_path):
    lines = LAW.copy()
    lines[1] = "O GOVERNADOR DO ESTADO DE GOIAS decreta sobre convenio com o Estado do Acre."
    assert assess(tmp_path, lines)["bucket"] == "metadata_only"


def test_reviewed_scanned_packet_cannot_become_facsimile_of_enacted_law():
    import overlay.ingest.parsers.sapl.ac_identity as identity
    digest, receipt = next((k, v) for k,v in identity.REVIEWS.items() if v["inventory"]["id"] == 3647)
    row = receipt["inventory"]
    raw = {"sha256": digest, "kind": "pdf", "text": "", "bucket": "metadata_only", "evidence": {}}
    result = identity._reviewed(row, raw)
    assert not result["evidence"]["identity_verified"]
    assert result["bucket"] == "metadata_only"
    assert result["reason"] == "unverified_legislative_attachment"
    result.update(status="captured",receipt={"url": row["texto_integral"].replace("http:", "https:"),
                                             "id": row["id"], "sha256": digest})
    assert "url" not in identity.fallback(row, result)["original"]


@pytest.mark.parametrize("dateline", ["Rio  Branco, 4 de março de 1999.",
                                      "Rio Branco, em 4 de março de 1999."])
def test_operative_article_stops_before_dateline(dateline):
    from overlay.ingest.parsers.sapl.ac_identity import _assess_text

    reason, evidence = _assess_text(ROW, "\n".join([*LAW[:4], dateline, LAW[-1]]))
    assert reason == "verified_original_text"
    assert evidence["article_lines"] == [2, 3, 4]
