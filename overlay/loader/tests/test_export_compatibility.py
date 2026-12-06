import json

from overlay.loader import answer, export_corpus
from overlay.loader.corpus import OVERLAY


def seed(tmp_path, **changes):
    record = json.loads(
        (OVERLAY / "fixtures/raw/fixture_stub/sample.json").read_text()
    )["records"][0]
    record.update(changes)
    (tmp_path / "fixture_stub.jsonl").write_text(json.dumps(record) + "\n")
    return record


def test_export_fixture_docs_to_index(tmp_path):
    record = seed(
        tmp_path, articles=["Art. 1º Texto da lei.", "Art. 52-A. Outro texto."]
    )
    files = export_corpus(tmp_path, tmp_path / "state")
    corpus = json.loads(files[0].read_text())
    assert corpus["text_uid"] == record["id"]
    assert [(a["num"], a["texte"]) for a in corpus["articles"]] == [
        ("1", record["articles"][0]),
        ("52-A", record["articles"][1]),
    ]
    reply = answer("Leia o art. 52-A da lei 100.", store_dir=tmp_path)
    assert reply["citation_details"][0]["article"] == "52-A"


def test_unknown_article_suffix_cannot_match_base_article(tmp_path):
    seed(tmp_path)
    assert answer("Leia o art. 1-A da lei 100.", store_dir=tmp_path)["citations"] == []


def test_revoked_without_dated_history_is_never_current(tmp_path):
    record = seed(tmp_path, status="revoked")
    [path] = export_corpus(tmp_path, tmp_path / "state")
    [article] = json.loads(path.read_text())["articles"]
    assert article["versions"][0]["status"] == "revoked"
    reply = answer("Leia o art. 1 da lei 100.", store_dir=tmp_path)
    assert reply["quotes"] == []
    detail, = reply["citation_details"]
    assert detail["status"] == "revoked" and detail["effective_from"] is None
    assert detail["status_observed_at"] == record["fetched_at"][:10]
    assert detail["status_observed_at"] in reply["text"]


def test_snapshot_without_historical_evidence_has_no_open_past_in_native_index(
    tmp_path,
):
    source = seed(tmp_path)
    [file] = export_corpus(tmp_path, tmp_path / "state")
    doc = json.loads(file.read_text())
    assert doc["effect_date"] == source["fetched_at"][:10]
    assert source["fetched_at"][:10] in doc["articles"][0]["nota"]
    assert "histórico" in doc["articles"][0]["nota"]


def test_unavailable_wording_names_recorded_topic_without_supplying_operative_quote(
    tmp_path,
):
    text = "Art. 4º Há as seguintes medidas de proteção aplicáveis pelo conselho: I - registro."
    seed(
        tmp_path,
        articles=[{"number": "4", "text": text, "history": "unavailable"}],
        text=text,
    )
    reply = answer(
        "Qual era o art. 4 da Lei 100?", store_dir=tmp_path, as_of="2001-02-03"
    )
    [path] = export_corpus(tmp_path, tmp_path / "state")
    note = json.loads(path.read_text())["articles"][0]["nota"]
    assert "A cópia consultada menciona medidas de proteção." in note
    assert "I - registro" not in note
    assert "medidas de proteção" in reply["text"]
    assert reply["quotes"] == []
    assert "I - registro" not in reply["text"]
    assert reply["citation_details"][0]["status"] == "unknown"


def test_topic_can_come_from_a_scope_phrase_without_an_enumeration(tmp_path):
    text = "Art. 4º Os registros ficam sujeitos às medidas de proteção."
    seed(tmp_path, articles=[{"number": "4", "text": text}], text=text)
    reply = answer(
        "Qual era o art. 4 da Lei 100?", store_dir=tmp_path, as_of="2001-02-03"
    )
    assert "A cópia consultada menciona medidas de proteção." in reply["text"]
    assert not reply["quotes"]


def test_repeated_provision_numbers_keep_the_main_text_and_annex_address(tmp_path):
    main = {
        "number": "3",
        "text": "Art. 3º Regras de registro.",
        "title_path": "Capítulo I",
    }
    annex = {
        "number": "3",
        "text": "Art. 3º Os navios recebem registro especial.",
        "title_path": "Anexo II > Navegação",
    }
    seed(tmp_path, articles=[main, annex], text=main["text"] + "\n" + annex["text"])
    [file] = export_corpus(tmp_path, tmp_path / "state")
    primary, secondary = json.loads(file.read_text())["articles"]
    assert primary.get("num_key", "3") == "3"
    assert secondary["num_key"] != "3"
    reply = answer(
        "Quais registros de navios exige o art. 3 do Anexo II da Lei 100?",
        store_dir=tmp_path,
    )
    assert reply["citation_details"][0]["article_key"] == secondary["num_key"]
    assert reply["quotes"][0]["quote"] == annex["text"]


def test_unreviewed_gazette_schedules_identify_only_their_source_pages(tmp_path):
    from overlay.native.export import native_document

    record = seed(tmp_path, articles=[
        {"number": "1", "text": "A despesa é fixada."},
        {"number": "2", "text": "Tabela de despesas.", "gazette_table_regions": [{"page": 65}],
         "table_transcription_quality": "machine_transcription_unreviewed"}],
        transcription={"table_quality": "machine_transcription_unreviewed"},
        gazette_pages=[{"page": n, "source_url": f"https://example.org/page/{n}"} for n in (64, 65)])
    first, second, body = native_document(record)["articles"]
    assert "OCR" not in first["nota"]
    assert "OCR" in second["nota"] and "page/65" in second["nota"] and "page/64" not in second["nota"]
    assert all(f"page/{n}" in body["nota"] for n in (64, 65))


def test_cdc_reader_carries_source_commencement_separately_from_capture_date():
    from overlay.ingest.parsers.federal.official_sources import parse_senado_document
    from overlay.native.export import native_document

    capture = json.loads((OVERLAY / "fixtures/raw/federal/sample.json").read_bytes())
    record = parse_senado_document(capture, {})
    article = next(a for a in native_document(record)["articles"] if a["num"] == "49")
    assert "Início de vigência do ato: 1991-03-11." in article["nota"]
    assert record["fetched_at"][:10] in article["nota"]
    assert "histórico" in article["nota"]


def test_revoked_act_with_open_article_version_reaches_index_and_dated_answer(tmp_path):
    original = {
        "text": "Art. 1º Antiga redação.", "effective_from": "2000-01-01",
        "effective_to": "2004-12-31", "status": "superseded", "amended_by": None,
        "evidence": "publication",
    }
    later = dict(original, text="Art. 1º Nova redação.", effective_from="2005-01-01",
                 effective_to=None, status="in_force")
    seed(tmp_path, status="revoked", articles=[{
        "number": "1", "text": later["text"], "history": "verified",
        "versions": [original, later],
    }])
    [path] = export_corpus(tmp_path, tmp_path / "state")
    versions = json.loads(path.read_text())["articles"][0]["versions"]
    assert versions[-1]["status"] == "revoked"
    assert versions[0]["status"] == "superseded"
    for day, expected in [("2002-02-02", "superseded"), ("2010-01-01", "unknown"),
                          ("2026-12-02", "revoked"), ("2026-12-05", "revoked")]:
        reply = answer("Leia o art. 1 da lei 100.", store_dir=tmp_path, as_of=day)
        assert reply["citation_details"][0]["status"] == expected
        assert bool(reply["quotes"]) == (expected == "superseded")


def test_annex_cannot_establish_commencement_for_enclosing_law():
    from overlay.ingest.parsers.federal.official_sources import _act_commencement

    article = {"number": "4", "title_path": "ANEXO II",
               "text": "Art. 4º Este decreto entra em vigor na data de sua publicação."}
    assert _act_commencement([article], "2020-01-01", "decreto") is None


def test_act_revocation_preserves_verified_earlier_vacatio(tmp_path):
    version = {
        "text": "Art. 1º Aplicação futura.", "effective_from": "2026-11-01",
        "effective_to": "2026-12-03", "status": "not_yet_in_force", "amended_by": None,
        "evidence": "commencement_clause",
    }
    seed(tmp_path, status="revoked", articles=[{
        "number": "1", "text": version["text"], "history": "verified", "versions": [version],
    }])
    reply = answer("Leia o art. 1 da lei 100.", store_dir=tmp_path, as_of="2026-12-01")
    assert reply["citation_details"][0]["status"] == "not_yet_in_force"


def test_article_repeal_notice_is_honored_when_parent_act_is_current(tmp_path):
    article = {"number": "1", "text": "Art. 1º (Revogado pela Lei 200).", "status": "revoked"}
    seed(tmp_path, status="in_force", articles=[article])
    [path] = export_corpus(tmp_path, tmp_path / "state")
    item = json.loads(path.read_text())["articles"][0]
    assert "versions" in item
    assert item["versions"][0]["status"] == "revoked"
    assert "dispositivo" in item["nota"].lower()
    reply = answer("Leia o art. 1 da lei 100.", store_dir=tmp_path, as_of="2026-12-02")
    assert reply["citation_details"][0]["status"] == "revoked"
    assert reply["quotes"] == []
    assert "dispositivo" in reply["text"].lower()
    assert "norma foi revogada" not in reply["text"]


def test_ocr_label_reaches_native_reader_and_quotes_without_changing_quoted_source(tmp_path):
    text = "Art. 1º A assembleia estabelece o prazo para registro."
    seed(tmp_path, text=text, articles=[{"number": "1", "text": text}], extraction_method="pdf_with_ocr_por")
    [path] = export_corpus(tmp_path, tmp_path / "state")
    [article] = json.loads(path.read_text())["articles"]
    assert "texto obtido por reconhecimento óptico" in article["nota"].lower()
    reply = answer("Leia o art. 1 da lei 100.", store_dir=tmp_path)
    [quotation] = reply["quotes"]
    assert quotation["quote"] == text
    assert "reconhecimento óptico" in quotation["transcription_note"]
    assert quotation["transcription_note"] in reply["text"]


def test_attachment_ocr_does_not_relabel_ordinary_statutory_articles(tmp_path):
    from overlay.native.export import native_document
    original = {"number": "1", "text": "Art. 1º Institui o programa."}
    annex = {"number": "anexos", "text": "Tabela do programa."}
    source = seed(tmp_path, articles=[original, annex], attachment_captures=[
        {"extraction_method": "ocr_por", "status": "transcribed"}])
    first, table, body = native_document(source)["articles"]
    assert "reconhecimento óptico" not in first["nota"]
    assert "reconhecimento óptico" in table["nota"]
    assert "reconhecimento óptico" in body["nota"]


def test_native_original_language_provenance_follows_publisher(tmp_path):
    from overlay.loader.corpus import corpus_document

    record = seed(tmp_path)
    for source, url in (
        ("federal", "https://legis.senado.leg.br/norma/549954"),
        ("sp_estadual", "https://www.al.sp.gov.br/norma/6374"),
        ("sp_municipal", "https://www.imprensaoficial.com.br/PortalIO/DO/GatewayPDF.aspx"),
    ):
        doc = dict(record, source_id=source, source_url=url)
        assert corpus_document(doc)["translation"] == "officiel"
        assert corpus_document(dict(doc, translation="automatique"))["translation"] == "automatique"
    doc = dict(record, source_id="federal", source_url="https://example.org/senado.leg.br")
    assert corpus_document(doc).get("translation") != "officiel"

def test_federal_repeal_evidence_reaches_native_reader():
    from overlay.ingest.parsers.federal.official_sources import parse_senado_document
    from overlay.native.export import native_document

    # Senate detail 518647, Decreto 96.007/1988, points to the 13 May 1991 edition.
    xml = """<root><documento id="518647"><vides><vide>
        <codnormaposterior>570701</codnormaposterior><edicao>13836914</edicao>
        <datapub>13/05/1991</datapub><itens/>
        <comentario>Declaração de Revogação Permanente da Norma no Todo</comentario>
        </vide></vides></documento></root>"""
    doc = parse_senado_document({"urn": "urn:lex:br:federal:decreto:1988-05-03;96007",
                                 "senado_xml": xml, "fetched_at": "2026-12-02T10:00:00Z"}, {})
    article = native_document(doc)["articles"][0]
    assert "https://legis.senado.leg.br/dadosabertos/legislacao/570701" in article["nota"]
    assert "13836914" in article["nota"]
    assert "Início de vigência" not in article["nota"]


def test_automatic_budget_grid_discloses_ocr_in_the_annex(tmp_path):
    from overlay.loader.corpus import transcription_note
    record = seed(tmp_path, extraction_method="html", attachment_captures=[
        {"status": "transcribed", "extraction_method": "publisher_budget_grid"}
    ])
    assert "OCR" in transcription_note(record, {"number": "anexos"})
    assert transcription_note(record, {"number": "1"}) is None


def test_named_annex_cites_its_exported_identifier_and_exact_text(tmp_path):
    annexes = [
        {"number": "anexo", "text": "ANEXO\nQuadro de cargos."},
        {"number": "anexo-II", "text": "ANEXO II\nQuadro de despesas."},
        {"number": "anexo-unico", "text": "ANEXO ÚNICO\nQuadro de receitas."},
    ]
    seed(tmp_path, articles=annexes, text="\n".join(row["text"] for row in annexes))
    [file] = export_corpus(tmp_path, tmp_path / "state")
    exported = json.loads(file.read_text())["articles"]
    for label, original, entry in zip(("Anexo", "Anexo II", "Anexo único"), annexes, exported, strict=True):
        reply = answer(f"Qual o {label} da Lei 100?", store_dir=tmp_path)
        assert reply["citation_details"][0]["article"] == entry["num"] == original["number"]
        assert reply["quotes"][0]["quote"] == original["text"]
        assert reply["text"].splitlines()[0].endswith(f", {label}.")
    assert answer("Qual o Anexo IV da Lei 100?", store_dir=tmp_path)["citations"] == []


def test_article_explicitly_in_annex_requires_that_annex(tmp_path):
    primary = {"number": "3", "text": "Art. 3º Cadastro da frota de navios."}
    annexes = [
        {"number": "3", "text": "Art. 3º Cadastro da frota de navios.", "title_path": "Anexo I > Cadastro"},
        {"number": "3", "text": "Art. 3º Aplica-se a regra geral.", "title_path": "ANEXO II > Cadastro"},
    ]
    seed(tmp_path, articles=[primary, *annexes], text="\n".join(a["text"] for a in [primary, *annexes]))
    question = "O que diz o art. 3 do Anexo II da Lei 100 sobre cadastro da frota de navios?"
    reply = answer(question, store_dir=tmp_path)
    assert reply["text"].splitlines()[0].endswith("art. 3 do ANEXO II.")
    assert reply["quotes"][0]["quote"] == annexes[1]["text"]
    assert reply["citation_details"][0]["title_path"] == annexes[1]["title_path"]
    assert answer(question.replace("Anexo II", "Anexo III"), store_dir=tmp_path)["citations"] == []
