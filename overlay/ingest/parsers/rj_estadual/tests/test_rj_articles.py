import json
import yaml

from overlay.ingest.core.runner import REPO_ROOT, resolve_parser, run_ingest


def test_captured_alerj_law(tmp_path):
    path = REPO_ROOT / "overlay/manifests/rj_estadual.yaml"
    code, report = run_ingest(manifest_path=path, store_dir=tmp_path)
    assert code == 0, report
    manifest = yaml.safe_load(path.read_text())
    doc, = resolve_parser(manifest["parser"]).parse(
        REPO_ROOT / manifest["url"].removeprefix("fixture://") / manifest["index_count_query"]["capture"]["filename"], manifest)
    assert doc["id"].endswith("2024-05-23;10387")
    assert doc["status"] == "in_force"
    assert doc["date"] == "2024-05-23"
    assert doc["publication_date"] == "2024-05-24"
    assert doc["commencement_date"] == "2024-05-24"
    assert doc["publication_source"] == doc["source_url"] + "#_Section2"
    assert [article["number"] for article in doc["articles"]] == ["1", "2", "3"]
    assert "23 DE OUTUBRO" in doc["articles"][1]["text"]
    assert "CLAUDIO CASTRO" not in doc["articles"][2]["text"]
    assert doc["capture"]["sha256"].startswith("070acaa0")


def test_1975_revoked_acts_with_annexes_and_item_boundaries():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    parser = resolve_parser("rj_estadual")
    result = parser.parse_inventory(REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975", manifest)
    assert [f.id for f in result.failures] == ["99c5dfbca0b119d383257e68007a0959"]
    by_number = {d["number"]: d for d in result.documents}
    first, second = by_number["1"], by_number["2"]
    assert first["status"] == second["status"] == "revoked"
    assert [a["number"] for a in first["articles"]] == [str(i) for i in range(1, 40)]
    assert [a["number"] for a in second["articles"]] == ["1", "2", "3"]
    assert "ANEXO I" in first["text"] and "Chefe de Gabinete" in first["text"]
    assert "ANEXO I" not in first["articles"][-1]["text"]


def test_chapter_and_article_boundaries_hold_when_typography_changes():
    import gzip
    import pytest
    from overlay.ingest.parsers.rj_estadual.parser import extract
    cap = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/lei_10387_2024.html.gz"
    body = gzip.open(cap).read()
    no_bold = body.replace(b'<b><font face="Arial">Art. 2\xba</font></b>',
                           b'<font face="Arial">Art. 2\xba</font>')
    with pytest.raises(ValueError, match="boundar"):
        extract(no_bold)
    quoted = body.replace(b"23 DE OUTUBRO", b'23 DE OUTUBRO<br><b>Art. 12</b> texto citado')
    with pytest.raises(ValueError, match="boundar"):
        extract(quoted)
    arch = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    first = next(d for d in resolve_parser("rj_estadual").parse_inventory(arch, manifest).documents
                 if d["number"] == "1")
    assert "CAPÍTULO II" not in first["articles"][4]["text"]


def test_annex_pairs_every_office_with_its_published_grade_and_headcount():
    arch = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    first = next(d for d in resolve_parser("rj_estadual").parse_inventory(arch, manifest).documents
                 if d["number"] == "1")
    assert "DAS 6 | Inspetor Regional | 9" in first["text"]
    assert "DAS 6 | Diretor de Divisão | 6" in first["text"]
    assert "DAS 6 | Assistente | 10" in first["text"]


def test_status_contains_literal_publisher_value_and_byte_receipt():
    m = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    origin = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    result = resolve_parser("rj_estadual").parse_inventory(origin, m)
    for doc in result.documents:
        if doc["number"] not in {"1", "2"}:
            continue
        assert doc["status_evidence"] == {"source_url": doc["source_url"], "sha256": doc["capture"]["sha256"],
                                          "field": "Texto da Lei", "value": "Revogado"}


def test_assembly_promulgation_is_preserved_outside_the_articles():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    result = resolve_parser("rj_estadual").parse_inventory(archive, manifest)
    docs = {d["number"]: d for d in result.documents}
    for number in ("8", "9"):
        doc = docs[number]
        assert doc["status"] == "in_force"
        assert len(doc["articles"]) == 2
        assert "O Presidente da Assembléia Legislativa" in doc["text"]
        assert "JOSÉ PINTO" not in doc["articles"][-1]["text"]


def test_normal_source_replays_current_and_historic_numbered_acts(tmp_path):
    path = REPO_ROOT / "overlay/manifests/rj_estadual.yaml"
    code, report = run_ingest(manifest_path=path, store_dir=tmp_path)
    assert code == 0, report
    assert report["full_text"] >= 5
    assert report["store_count"] == report["full_text"] + report["metadata_only"] == report["inventory_count"]
    docs = [json.loads(line) for line in (tmp_path / "partial" / "rj_estadual.jsonl").read_text().splitlines()]
    assert report["inventory"]["status"] == "partial"
    assert report["inventory"]["catalogue_records"] == 10361
    assert report["inventory_count"] == 10360
    for number, date, publication, count in [
        ("661", "1983-05-23", "1983-05-24", 3),
        ("662", "1983-06-15", "1983-06-16", 2),
        ("663", "1983-06-29", "1983-07-01", 6),
    ]:
        act, = [doc for doc in docs if doc["number"] == number and doc.get("date") == date]
        assert act["publication_date"] == act["commencement_date"] == publication
        assert [article["number"] for article in act["articles"]] == [str(n) for n in range(1, count + 1)]
    assert act["printed_signature_date"] == "1983-06-30"
    assert act["date_source"] == "publisher_heading"
    for number, articles, status in [
        ("603", ["1", "2", "3", "4"], "revoked"),
        ("604", ["1", "2"], "in_force"),
        ("605", ["1", "2", "3"], "in_force"),
    ]:
        law, = [d for d in docs if d["number"] == number and d["date"] == "1982-11-24"]
        assert law["status"] == status
        assert law["publication_date"] == "1982-11-25"
        assert [article["number"] for article in law["articles"]] == articles
        if number == "604":
            assert "596" in law["articles"][0]["text"]
    law664, = [doc for doc in docs if doc["number"] == "664" and doc.get("date") == "1983-07-06"]
    assert [article["number"] for article in law664["articles"]] == ["1", "2"]
    assert law664["publication_date"] == law664["commencement_date"] == "1983-07-07"
    assert law664["status"] == "in_force"
    law665, = [doc for doc in docs if doc["number"] == "665" and doc.get("date") == "1983-07-07"]
    assert [article["number"] for article in law665["articles"]] == ["1", "2"]
    assert law665["publication_date"] == law665["commencement_date"] == "1983-07-08"
    assert law665["status"] == "in_force"
    law666, = [doc for doc in docs if doc["number"] == "666" and doc.get("date") == "1983-07-21"]
    assert [article["number"] for article in law666["articles"]] == ["1", "2"]
    assert law666["catalogue_date"] == "1983-06-23"
    assert law666["publication_date"] == law666["commencement_date"] == "1983-07-27"
    assert law666["status"] == "revoked"
    law667, = [doc for doc in docs if doc["number"] == "667" and doc.get("date") == "1983-07-25"]
    assert [article["number"] for article in law667["articles"]] == ["1", "2", "3"]
    assert "(1833)" in law667["articles"][0]["text"]
    assert law667["publication_date"] == law667["commencement_date"] == "1983-07-26"
    assert law667["status"] == "in_force"
    law668, = [doc for doc in docs if doc["number"] == "668" and doc.get("date") == "1983-08-29"]
    assert [article["number"] for article in law668["articles"]] == ["1", "2"]
    assert law668["publication_date"] == law668["commencement_date"] == "1983-08-30"
    assert law668["status"] == "in_force"
    law669, = [doc for doc in docs if doc["number"] == "669" and doc.get("date") == "1983-09-01"]
    assert [article["number"] for article in law669["articles"]] == ["1", "2"]
    assert "Fica revogada a Lei nº 661" in law669["articles"][0]["text"]
    assert "23 de maio de 1983" in law669["articles"][0]["text"]
    assert law669["publication_date"] == "1983-09-02"
    assert not law669.get("commencement_date")
    assert law669["status"] == "in_force"
    law670, = [doc for doc in docs if doc["number"] == "670" and doc.get("date") == "1983-09-06"]
    assert [article["number"] for article in law670["articles"]] == ["1", "2"]
    assert law670["publication_date"] == law670["commencement_date"] == "1983-09-08"
    assert law670["status"] == "in_force"
    law671, = [doc for doc in docs if doc["number"] == "671" and doc.get("date") == "1983-09-06"]
    assert [article["number"] for article in law671["articles"]] == ["1", "2"]
    assert law671["date_source"] == "publisher_heading"
    assert law671["catalogue_date"] == "1983-08-30"
    assert law671["printed_signature_date"] == "1983-09-08"
    assert law671["publication_date"] == law671["commencement_date"] == "1983-09-08"
    assert law671["status"] == "in_force"
    law672, = [doc for doc in docs if doc["number"] == "672" and doc.get("date") == "1983-09-08"]
    assert [article["number"] for article in law672["articles"]] == [str(n) for n in range(1, 15)]
    assert law672["publication_date"] == law672["commencement_date"] == "1983-09-09"
    assert "12 de setembro de 1983" in law672["publisher_edition_note"]
    assert law672["status"] == "in_force"
    law673, = [doc for doc in docs if doc["number"] == "673" and doc.get("date") == "1983-09-16"]
    assert law673["availability"] == "metadata_only"
    assert law673["metadata_only_reason"] == "corrupt_article_3_opening_hours"
    assert law673["articles"] == []
    assert law673["publication_date"] == "1983-09-20"
    assert law673["status"] == "in_force"
    law674, = [doc for doc in docs if doc["number"] == "674" and doc.get("date") == "1983-09-16"]
    assert law674["availability"] == "metadata_only"
    assert law674["metadata_only_reason"] == "unverifiable_article_1_credit_deadline"
    assert law674["articles"] == []
    assert law674["publication_date"] == "1983-09-20"
    assert law674["status"] == "in_force"
    law675, = [doc for doc in docs if doc["number"] == "675" and doc.get("date") == "1983-09-16"]
    assert law675["availability"] == "metadata_only"
    assert law675["metadata_only_reason"] == "conflicting_promulgation_identity"
    assert law675["publication_date"] == "1983-09-20"
    law676, = [doc for doc in docs if doc["number"] == "676" and doc.get("date") == "1983-09-29"]
    assert [article["number"] for article in law676["articles"]] == ["1", "2"]
    assert law676["publication_date"] == law676["commencement_date"] == "1983-09-30"
    assert law676["status"] == "in_force"
    law677, = [doc for doc in docs if doc["number"] == "677" and doc.get("date") == "1983-09-29"]
    assert [article["number"] for article in law677["articles"]] == ["1", "2"]
    assert law677["publication_date"] == law677["commencement_date"] == "1983-09-30"
    assert law677["status"] == "in_force"
    law678, = [doc for doc in docs if doc["number"] == "678" and doc.get("date") == "1983-10-25"]
    assert [article["number"] for article in law678["articles"]] == ["1", "2"]
    assert "art. 456" in law678["text"]
    assert law678["publication_date"] == law678["commencement_date"] == "1983-10-26"
    assert law678["status"] == "in_force"
    law679, = [doc for doc in docs if doc["number"] == "679" and doc.get("date") == "1983-11-07"]
    assert [article["number"] for article in law679["articles"]] == ["1", "2"]
    assert law679["printed_signature_date"] == "1983-11-08"
    assert law679["publication_date"] == law679["commencement_date"] == "1983-11-09"
    assert law679["status"] == "in_force"
    law680, = [doc for doc in docs if doc["number"] == "680" and doc.get("date") == "1983-11-08"]
    assert [article["number"] for article in law680["articles"]] == [str(n) for n in range(1, 11)]
    assert all("VETADO" in article["text"] for article in law680["articles"][5:8])
    assert "711/83" not in law680["articles"][5]["text"]
    assert "711/83" in law680["articles"][5]["editorial_notes"][0]
    assert law680["catalogue_date"] == "1983-10-25"
    assert law680["publication_date"] == law680["commencement_date"] == "1983-11-09"
    assert law680["status"] == "revoked"
    law681, = [doc for doc in docs if doc["number"] == "681" and doc.get("date") == "1983-11-11"]
    assert [article["number"] for article in law681["articles"]] == [str(n) for n in range(1, 9)]
    assert "revogadas a disposições" in law681["articles"][-1]["text"]
    assert law681["publication_date"] == law681["commencement_date"] == "1983-11-14"
    assert law681["status"] == "revoked"
    law682, = [doc for doc in docs if doc["number"] == "682" and doc.get("date") == "1983-11-18"]
    assert [article["number"] for article in law682["articles"]] == ["1", "2", "3"]
    assert law682["consolidated"]
    assert "01 de outubro" in law682["articles"][0]["text"]
    assert "29 de junho" not in law682["articles"][0]["text"]
    assert "29 de junho" in law682["text"]
    assert law682["articles"][0]["editorial_notes"] == ["Nova redação dada pela Lei nº 4318/2004."]
    assert law682["catalogue_date"] == "1983-12-02"
    assert law682["printed_signature_date"] == "1983-11-20"
    assert law682["publication_date"] == law682["commencement_date"] == "1983-11-21"
    law683, = [doc for doc in docs if doc["number"] == "683" and doc.get("date") == "1983-11-18"]
    assert [article["number"] for article in law683["articles"]] == ["1", "2"]
    assert "MESTA" in law683["text"].upper()
    assert "MISTA" in law683["articles"][0]["text"].upper()
    assert law683["publication_date"] == law683["commencement_date"] == "1983-11-21"
    assert law683["status"] == "in_force"
    law684, = [doc for doc in docs if doc["number"] == "684" and doc.get("date") == "1983-11-21"]
    assert [article["number"] for article in law684["articles"]] == ["1", "2"]
    assert "parágrafo único" in law684["articles"][0]["text"].lower()
    assert law684["publication_date"] == law684["commencement_date"] == "1983-11-22"
    assert law684["status"] == "in_force"
    law685, = [doc for doc in docs if doc["number"] == "685" and doc.get("date") == "1983-11-24"]
    assert law685["title"] == "LEI Nº 685, DE 24 DE NOVEMBRO DE 1983."
    assert [article["number"] for article in law685["articles"]] == ["1", "2"]
    assert law685["publication_date"] == law685["commencement_date"] == "1983-11-25"
    assert law685["status"] == "in_force"
    for number, date, count, publication in [
        ("686", "1983-11-24", 2, "1983-11-25"),
        ("688", "1983-11-29", 11, "1983-11-30"),
        ("689", "1983-11-29", 7, "1983-11-30"),
    ]:
        act, = [doc for doc in docs if doc["number"] == number and doc.get("date") == date]
        assert [article["number"] for article in act["articles"]] == [str(n) for n in range(1, count + 1)]
        assert act["publication_date"] == act["commencement_date"] == publication
        assert act["status"] == "in_force"
    law690, = [doc for doc in docs if doc["number"] == "690" and doc.get("date") == "1983-12-01"]
    assert [article["number"] for article in law690["articles"]] == [str(n) for n in range(1, 6)]
    for article in law690["articles"][:2]:
        assert "790/1984" not in article["text"]
        assert article["editorial_notes"] == ["ver: Lei nº 790/1984."]
    assert "1975" in law690["articles"][0]["text"]
    assert law690["publication_date"] == law690["commencement_date"] == "1983-12-06"
    assert law690["status"] == "in_force"
    law691, = [doc for doc in docs if doc["number"] == "691" and doc.get("date") == "1983-12-05"]
    assert [article["number"] for article in law691["articles"]] == ["1", "2"]
    assert "majores pm" in law691["articles"][0]["text"].lower()
    assert law691["publication_date"] == law691["commencement_date"] == "1983-12-06"
    assert law691["status"] == "revoked"
    law692, = [doc for doc in docs if doc["number"] == "692" and doc.get("date") == "1983-12-05"]
    assert law692["metadata_only_reason"] == "duplicate_article_5_in_publisher_edition"
    assert law692["publication_date"] == "1983-12-07"
    law693, = [doc for doc in docs if doc["number"] == "693" and doc.get("date") == "1983-12-12"]
    assert [article["number"] for article in law693["articles"]] == ["1", "2"]
    assert "Loja Méier - AMORC" in law693["articles"][0]["text"]
    assert law693["publication_date"] == law693["commencement_date"] == "1983-12-14"
    law694, = [doc for doc in docs if doc["number"] == "694" and doc.get("date") == "1983-12-13"]
    assert law694["metadata_only_reason"] == "missing_investment_budget_annexes"
    assert law694["articles"] == []
    assert law694["publication_date"] == "1983-12-14"
    assert law694["status"] == "revoked"
    law695, = [doc for doc in docs if doc["number"] == "695" and doc.get("date") == "1983-12-13"]
    assert law695["metadata_only_reason"] == "missing_detailed_budget_annexes"
    assert law695["articles"] == []
    assert law695["publication_date"] == "1983-12-14"
    assert law695["status"] == "revoked"
    law696, = [doc for doc in docs if doc["number"] == "696" and doc.get("date") == "1983-12-13"]
    assert [article["number"] for article in law696["articles"]] == ["1", "2"]
    assert "Pró-Ciência e Pró-Técnica" in law696["articles"][0]["text"]
    assert law696["printed_signature_date"] == "1983-12-14"
    assert law696["publication_date"] == law696["commencement_date"] == "1983-12-15"
    assert law696["status"] == "in_force"
    law697, = [doc for doc in docs if doc["number"] == "697" and doc.get("date") == "1983-12-13"]
    assert [article["number"] for article in law697["articles"]] == ["1", "2", "3"]
    assert "publicação revogadas" in law697["articles"][-1]["text"]
    assert law697["printed_signature_date"] == "1983-12-14"
    assert law697["publication_date"] == law697["commencement_date"] == "1983-12-15"
    assert law697["status"] == "in_force"
    law698, = [doc for doc in docs if doc["number"] == "698" and doc.get("date") == "1983-12-14"]
    assert [article["number"] for article in law698["articles"]] == ["1", "2"]
    assert law698["catalogue_date"] == "1983-12-07"
    assert "13 de dezembro" in law698["publisher_edition_note"]
    assert "printed_signature_date" not in law698
    assert law698["publication_date"] == law698["commencement_date"] == "1983-12-15"
    assert law698["status"] == "in_force"
    law699, = [doc for doc in docs if doc["number"] == "699" and doc.get("date") == "1983-12-14"]
    assert law699["metadata_only_reason"] == "unverifiable_staffing_annex_table_alignment"
    assert law699["articles"] == []
    assert law699["publication_date"] == "1983-12-19"
    assert "commencement_date" not in law699
    assert law699["status"] == "in_force"
    law700, = [doc for doc in docs if doc["number"] == "700" and doc.get("date") == "1983-12-15"]
    assert [article["number"] for article in law700["articles"]] == [str(n) for n in range(1, 7)]
    assert law700["publication_date"] == law700["commencement_date"] == "1983-12-19"
    assert law700["status"] == "in_force"
    law701, = [doc for doc in docs if doc["number"] == "701" and doc.get("date") == "1983-12-16"]
    assert [article["number"] for article in law701["articles"]] == ["1", "2"]
    assert "Art. 3º" in law701["articles"][0]["text"]
    assert "1º de novembro de 1983" in law701["articles"][0]["text"]
    assert law701["publication_date"] == law701["commencement_date"] == "1983-12-19"
    assert law701["status"] == "revoked"
    law702, = [doc for doc in docs if doc["number"] == "702" and doc.get("date") == "1983-12-16"]
    assert [article["number"] for article in law702["articles"]] == ["1", "2"]
    assert law702["publication_date"] == law702["commencement_date"] == "1983-12-19"
    assert law702["retroactive_effects_from"] == "1983-12-05"
    assert law702["status"] == "in_force"
    law703, = [doc for doc in docs if doc["number"] == "703" and doc.get("date") == "1983-12-19"]
    assert [article["number"] for article in law703["articles"]] == ["1", "2", "3"]
    assert law703["publication_date"] == law703["commencement_date"] == "1983-12-20"
    assert law703["status"] == "in_force"
    law704, = [doc for doc in docs if doc["number"] == "704" and doc.get("date") == "1983-12-19"]
    assert law704["metadata_only_reason"] == "missing_article_1_authorization_object"
    assert law704["articles"] == []
    assert law704["publication_date"] == "1983-12-20"
    assert law704["status"] == "in_force"
    law705, = [doc for doc in docs if doc["number"] == "705" and doc.get("date") == "1983-12-21"]
    assert [article["number"] for article in law705["articles"]] == ["1", "2", "3"]
    assert law705["catalogue_date"] == "1983-12-07"
    assert law705["publication_date"] == law705["commencement_date"] == "1983-12-22"
    assert law705["status"] == "revoked"
    law706, = [doc for doc in docs if doc["number"] == "706" and doc.get("date") == "1983-12-21"]
    assert [article["number"] for article in law706["articles"]] == ["1", "2"]
    assert law706["publication_date"] == law706["commencement_date"] == "1983-12-22"
    assert law706["status"] == "in_force"
    law707, = [doc for doc in docs if doc["number"] == "707" and doc.get("date") == "1983-12-21"]
    assert [article["number"] for article in law707["articles"]] == ["1", "2"]
    assert law707["publication_date"] == law707["commencement_date"] == "1983-12-22"
    assert law707["status"] == "in_force"
    assert law707["printed_signature_date"] == "1984-12-21"
    law708, = [doc for doc in docs if doc["number"] == "708" and doc.get("date") == "1983-12-21"]
    assert [article["number"] for article in law708["articles"]] == [str(n) for n in range(1, 7)]
    assert "Art. 17" in law708["articles"][0]["text"]
    assert "Art. 19" in law708["articles"][4]["text"]
    assert law708["articles"][3]["text"] == "Art. 4º - (Revogado)"
    assert "Lei 1685/90" in law708["articles"][3]["editorial_notes"][0]
    assert "É permitida a averbação" in law708["text"]
    assert law708["publication_date"] == law708["commencement_date"] == "1983-12-26"
    law709, = [doc for doc in docs if doc["number"] == "709" and doc.get("date") == "1983-12-23"]
    assert [article["number"] for article in law709["articles"]] == ["1", "2", "3", "4"]
    assert law709["publication_date"] == law709["commencement_date"] == "1983-12-26"
    assert law709["retroactive_effects_from"] == "1983-11-01"
    assert law709["status"] == "in_force"
    law710, = [doc for doc in docs if doc["number"] == "710" and doc.get("date") == "1983-12-23"]
    assert [article["number"] for article in law710["articles"]] == ["1", "2", "3", "4"]
    assert law710["publication_date"] == "1983-12-26"
    assert law710["commencement_date"] == "1984-01-01"
    assert law710["status"] == "revoked"
    law711, = [doc for doc in docs if doc["number"] == "711" and doc.get("date") == "1983-12-23"]
    assert [article["number"] for article in law711["articles"]] == ["1", "2", "3"]
    assert law711["articles"][0]["text"] == "Art. 1º - (Revogado)"
    assert "mandato eletivo parlamentar" in law711["text"]
    assert law711["articles"][0]["editorial_notes"] == ["Revogado pela Lei 2565/96"]
    assert "Lei nº 680" in law711["articles"][1]["text"]
    assert "Cr$612.000,00" in law711["articles"][1]["text"]
    assert law711["publication_date"] == law711["commencement_date"] == "1983-12-26"
    assert law711["status"] == "in_force"
    alias = "ac627f1f3535910003256583006d4389"
    main = "f432d58c97d3c1e403256583006d5f0d"
    law535, = [d for d in docs if d["number"] == "535" and ((d.get("date") or "").startswith("1982-") or d.get("year") == 1982)]
    assert law535["id"] == "urn:lex:br;rio.de.janeiro:estadual:lei:1982-03-23;535"
    assert [a["number"] for a in law535["articles"]] == ["1", "2", "3"]
    assert law535["publication_date"] == "1982-03-24"
    assert law535["publisher_aliases"][0]["publisher_id"] == alias
    assert main in law535["source_url"] and alias in law535["publisher_aliases"][0]["source_url"]
    assert any(item["id"] == alias and item.get("canonical_id") == law535["id"]
               for item in report["inventory"]["excluded"])
    for number, article_count, status in [("549", 3, "in_force"), ("551", 2, "revoked")]:
        law, = [d for d in docs if d["number"] == number and d.get("title", "").startswith(f"LEI Nº {number}, DE 30 DE JUNHO DE 1982")]
        assert law["id"].endswith(f"1982-06-30;{number}")
        assert (law["catalogue_date"], law["date_source"]) == ("1982-07-30", "signed_original")
        assert law["publication_date"] == "1982-07-01"
        assert len(law["articles"]) == article_count
        assert law["status"] == status
    budget, = [d for d in docs if d["number"] == "553" and d["date"] == "1982-07-08"]
    assert budget["date_source"] == "publisher_heading"
    assert budget["printed_signature_date"] == "1982-07-09"
    assert budget["publication_date"] == "1982-07-19"
    assert [article["number"] for article in budget["articles"]] == ["1", "2"]
    pension, = [d for d in docs if d["number"] == "552" and d["date"] == "1982-06-30"]
    assert pension["publication_date"] == "1982-07-01"
    assert [article["number"] for article in pension["articles"]] == list("123456")
    assert [a["text"].count("” V") for a in pension["articles"]] == [1, 1, 2, 1, 0, 0]
    assert "1º de fevereiro de 1983" in pension["articles"][4]["text"]
    assert "marcas vermelhas" in pension["publisher_edition_note"]
    law555, = [d for d in docs if d["number"] == "555" and d["availability"] == "full_text"]
    assert [article["number"] for article in law555["articles"]] == list("1234567")
    assert all(label in law555["articles"][5]["text"] for label in ("Art. 1", "Art. 3"))
    law556, = [d for d in docs if d["number"] == "556" and d["date"] == "1982-08-11"]
    assert [article["number"] for article in law556["articles"]] == ["1", "2", "3", "anexo"]
    schedule = law556["articles"][-1]["text"]
    assert "Assistente II | 08" in schedule and "Chefe de Setor | 03" in schedule
    assert "TOTAL | 54" in schedule
    brigade, = [d for d in docs if d["number"] == "558" and d["date"] == "1982-08-11"]
    assert [article["number"] for article in brigade["articles"]] == ["1", "2"]
    amendment = brigade["articles"][0]["text"]
    assert all(part in amendment for part in ("39111", "9230", "MÚSICOS", "COMUNICAÇÕES"))
    assert "39111" in brigade["publisher_edition_note"]
    revisions, = [d for d in docs if d["number"] == "559" and d["date"] == "1982-08-11"]
    assert revisions["consolidated"]
    assert [a["number"] for a in revisions["articles"]] == list("12345")
    assert "Art.217" in revisions["articles"][0]["text"]
    assert "Art. 222" in revisions["articles"][1]["text"]
    assert "Art. 104" in revisions["articles"][2]["text"]
    assert revisions["articles"][3]["text"] == "Art. 4º - (Revogado)"
    assert revisions["articles"][3]["editorial_notes"] == ["Revogação expressa pelo artigo 29 da Lei 1103/86"]
    seats, = [d for d in docs if d["number"] == "541" and d["date"] == "1982-04-22"]
    assert seats["consolidated"] and seats["status"] == "in_force"
    assert [article["number"] for article in seats["articles"]] == ["1", "2", "3"]
    assert seats["articles"][1]["text"] == "Art. 2º - (Revogado)"
    assert "Lei 561" in seats["articles"][1]["editorial_notes"][0]
    assert "Fica mantido o atual número de Vereadores" in seats["text"]
    benefits, = [d for d in docs if d["number"] == "491" and d["date"] == "1981-11-19"]
    assert benefits["consolidated"]
    assert [article["number"] for article in benefits["articles"]] == list("1234")
    fourth = benefits["articles"][3]
    assert "12 (doze) últimos anos" in fourth["text"]
    assert "2 (dois) últimos anos" not in fourth["text"]
    assert fourth["editorial_notes"] == ["Alterações feitas pelo art. 6º da Lei 956/85 V"]
    dated, = [d for d in docs if d["number"] == "572" and d["date"] == "1982-09-23"]
    assert dated["date_source"] == "publisher_heading"
    assert dated["printed_signature_date"] == "1982-12-23"
    assert dated["publication_date"] == "1982-09-24"
    veto, = [d for d in docs if d["number"] == "573" and d["date"] == "1982-09-27"]
    assert veto["publication_date"] == "1982-09-28"
    assert "8 de julho de 1999" in veto["publisher_edition_note"]
    for number, articles in [("574", ["1", "2"]), ("575", ["1", "2", "3"]), ("576", ["1", "2", "3"])]:
        law, = [d for d in docs if d["number"] == number and d["date"] == "1982-09-28"]
        assert law["date_source"] == "publisher_heading"
        assert law["printed_signature_date"] == law["publication_date"] == "1982-09-29"
        assert [a["number"] for a in law["articles"]] == articles
    pension_review, = [d for d in docs if d["number"] == "579" and d["date"] == "1982-10-18"]
    assert [a["number"] for a in pension_review["articles"]] == list("12345678")
    assert pension_review["publication_date"] == "1982-10-19"
    assert "1º de março de 1983" in pension_review["articles"][6]["text"]
    hazard, = [d for d in docs if d["number"] == "581" and d["date"] == "1982-10-20"]
    assert hazard["title"] == "LEI Nº 581, DE 20 DE OUTUBRO DE 1982."
    assert hazard["publication_date"] == "1982-10-21"
    assert hazard["commencement_date"] == "1982-11-01"
    assert [a["number"] for a in hazard["articles"]] == ["1", "2", "3", "4"]
    budget_1983, = [d for d in docs if d["number"] == "582" and d["date"] == "1982-10-21"]
    assert budget_1983["availability"] == "metadata_only"
    assert budget_1983["metadata_only_reason"] == "missing_detailed_budget_annexes"
    assert budget_1983["publication_date"] == "1982-10-22"
    assert not budget_1983["articles"]
    investments, = [d for d in docs if d["number"] == "583" and d["date"] == "1982-10-21"]
    assert investments["availability"] == "metadata_only"
    assert investments["metadata_only_reason"] == "missing_investment_budget_annexes"
    assert not investments["articles"]
    residency, = [d for d in docs if d["number"] == "584" and d["date"] == "1982-10-21"]
    assert residency["publication_date"] == "1982-10-22"
    assert residency["commencement_date"] == "1982-11-01"
    assert [a["number"] for a in residency["articles"]] == ["1", "2", "3"]
    code, = [d for d in docs if d["number"] == "585" and d["date"] == "1982-10-21"]
    assert [a["number"] for a in code["articles"]] == ["1", "2"]
    assert all(marker in code["articles"][0]["text"] for marker in ("Art. 3", "Art. 29", "Art. 115"))
    media, = [d for d in docs if d["number"] == "586" and d["date"] == "1982-10-21"]
    assert media["printed_signature_date"] == "1980-10-21"
    assert media["date_source"] == "publisher_heading"
    survivor, = [d for d in docs if d["number"] == "588" and d["date"] == "1982-10-21"]
    assert survivor["consolidated"] and survivor["status"] == "in_force"
    assert survivor["publication_date"] == survivor["commencement_date"] == "1982-10-22"
    assert survivor["retroactive_effects_from"] == "1975-07-17"
    assert [a["number"] for a in survivor["articles"]] == ["1", "2", "3", "4"]
    assert survivor["articles"][2]["text"] == "Art. 3º - (Revogado)"
    assert "serão abatidas" in survivor["text"]
    full_time, = [d for d in docs if d["number"] == "589" and d["date"] == "1982-10-25"]
    assert [a["number"] for a in full_time["articles"]] == list("12345")
    assert full_time["publication_date"] == full_time["commencement_date"] == "1982-10-26"
    assert "§ 4º" in full_time["articles"][0]["text"]
    assert "§ 2º" in full_time["articles"][1]["text"]
    fines, = [d for d in docs if d["number"] == "591" and d["date"] == "1982-10-27"]
    assert [a["number"] for a in fines["articles"]] == list("123456")
    assert fines["publication_date"] == fines["commencement_date"] == "1982-10-28"
    assert "30 de setembro de 1982" in fines["articles"][1]["text"]
    driver_pay, = [d for d in docs if d["number"] == "593" and d["date"] == "1982-11-03"]
    assert [a["number"] for a in driver_pay["articles"]] == ["1", "2", "3"]
    assert driver_pay["publication_date"] == "1982-11-03"
    assert driver_pay["commencement_date"] == "1983-01-01"
    minimum_wage, = [d for d in docs if d["number"] == "594" and d["date"] == "1982-11-03"]
    assert minimum_wage["publication_date"] == minimum_wage["commencement_date"] == "1982-11-04"
    assert minimum_wage["retroactive_effects_from"] == "1982-11-01"
    assert [a["number"] for a in minimum_wage["articles"]] == ["1", "2", "3"]
    return_to_service, = [d for d in docs if d["number"] == "595" and d["date"] == "1982-11-03"]
    assert [a["number"] for a in return_to_service["articles"]] == list("1234")
    assert return_to_service["publication_date"] == return_to_service["commencement_date"] == "1982-11-04"
    newsstands, = [d for d in docs if d["number"] == "596" and d["date"] == "1982-11-03"]
    assert newsstands["availability"] == "metadata_only"
    assert newsstands["metadata_only_reason"] == "missing_newsstand_model_annexes"
    lottery, = [d for d in docs if d["number"] == "616" and d["date"] == "1982-11-30"]
    assert lottery["availability"] == "metadata_only"
    assert lottery["metadata_only_reason"] == "missing_loterj_staffing_annexes"
    assert lottery["publication_date"] == "1982-12-01"
    placeholder, = [d for d in docs if d.get("publisher_id") == "f46400ecb28fce1403256b6d004dc3d5"]
    assert placeholder["status"] == "unknown"
    assert placeholder["availability"] == "metadata_only"
    assert placeholder["date"] is None
    tax_staff, = [d for d in docs if d["number"] == "619" and d["date"] == "1982-12-02"]
    assert tax_staff["consolidated"] and tax_staff["status"] == "in_force"
    assert tax_staff["publication_date"] == tax_staff["commencement_date"] == "1982-12-03"
    assert tax_staff["articles"][0]["text"] == "Art. 1º - (Revogado)"
    finance, = [d for d in docs if d["number"] == "624" and d["date"] == "1982-12-06"]
    assert finance["publication_date"] == "1982-12-07"
    assert finance["commencement_date"] == "1983-01-01"
    justice, = [d for d in docs if d["number"] == "625" and d["date"] == "1982-12-06"]
    assert justice["publication_date"] == "1982-12-07"
    assert justice["commencement_date"] == "1983-01-01"
    staffing, = [d for d in docs if d["number"] == "628" and d["date"] == "1982-12-07"]
    assert staffing["availability"] == "metadata_only"
    assert staffing["metadata_only_reason"] == "missing_staffing_annexes_i_to_iii"
    assert staffing["publication_date"] == "1982-12-08"
    mission, = [d for d in docs if d["number"] == "631" and d["date"] == "1982-12-20"]
    assert mission["availability"] == "full_text"
    assert mission["printed_signature_date"] == "1982-12-21"
    assert "22 de dezembro de 1981" in mission["publisher_edition_note"]
    assert "publication_date" not in mission and "commencement_date" not in mission
    paving, = [d for d in docs if d["number"] == "641" and d["date"] == "1982-12-30"]
    assert paving["availability"] == "full_text"
    assert paving["printed_signature_date"] == "1983-01-03"
    assert "6 de janeiro de 1982" in paving["publisher_edition_note"]
    assert "publication_date" not in paving and "commencement_date" not in paving
    for number in ("642", "643", "644", "645", "646"):
        law, = [d for d in docs if d["number"] == number and d["date"] == "1982-12-30"]
        assert law["printed_signature_date"] == "1983-01-03"
        assert law["publication_date"] == law["commencement_date"] == "1983-01-06"
    construction, = [d for d in docs if d["number"] == "647" and d["date"] == "1983-01-04"]
    assert construction["publication_date"] == "1983-01-05"
    assert "commencement_date" not in construction
    for number in ("651", "653", "655", "656"):
        law, = [d for d in docs if d["number"] == number and d["date"] == "1983-01-13"]
        assert law["printed_signature_date"] == "1983-01-14"
        assert law["publication_date"] == law["commencement_date"] == "1983-01-18"
    retailers, = [d for d in docs if d["number"] == "652" and d["date"] == "1983-01-13"]
    assert retailers["id"].endswith("1983-01-13;652")
    assert retailers["catalogue_date"] == "1983-02-17"
    assert retailers["printed_signature_date"] == "1983-01-14"
    assert retailers["publication_date"] == "1983-01-18"
    assert "commencement_date" not in retailers
    order, = [d for d in docs if d["number"] == "654" and d["date"] == "1983-01-13"]
    assert order["id"].endswith("1983-01-13;654")
    assert order["catalogue_date"] == "1983-01-06"
    assert order["printed_signature_date"] == "1983-01-14"
    assert order["publication_date"] == order["commencement_date"] == "1983-01-18"
    payroll, = [d for d in docs if d["number"] == "657" and d["date"] == "1983-04-05"]
    assert payroll["catalogue_date"] == "1983-03-29"
    assert payroll["publication_date"] == payroll["commencement_date"] == "1983-04-06"
    assert payroll["retroactive_effects_from"] == "1983-03-01"
    assert len(payroll["articles"]) == 18
    police_pay, = [d for d in docs if d["number"] == "658" and d["date"] == "1983-04-05"]
    assert police_pay["availability"] == "metadata_only"
    assert police_pay["metadata_only_reason"] == "missing_vertical_pay_scale_annex"
    assert police_pay["publication_date"] == "1983-04-06"
    for number in ("632", "633", "634", "635"):
        law, = [d for d in docs if d["number"] == number and d["date"] == "1982-12-20"]
        assert law["printed_signature_date"] == "1982-12-21"
        assert law["publication_date"] == law["commencement_date"] == "1982-12-22"
    for number in ("636", "638", "639", "640"):
        law, = [d for d in docs if d["number"] == number and d["date"] == "1982-12-23"]
        assert law["printed_signature_date"] == "1982-12-27"
        assert law["publication_date"] == law["commencement_date"] == "1982-12-29"
    assert not newsstands["articles"]
    association, = [d for d in docs if d["number"] == "597" and d["date"] == "1982-11-03"]
    assert [a["number"] for a in association["articles"]] == ["1", "2"]
    assert association["publication_date"] == association["commencement_date"] == "1982-11-04"
    appeals, = [d for d in docs if d["number"] == "598" and d["date"] == "1982-11-09"]
    assert [a["number"] for a in appeals["articles"]] == ["1", "2", "3"]
    assert "Art. 17" in appeals["articles"][0]["text"]
    assert "em vigor. 1º de janeiro" in appeals["articles"][2]["text"]
    assert "1º de janeiro de 1983" in appeals["publisher_edition_note"]
    assert appeals["publication_date"] == "1982-11-10"
    fire_education, = [d for d in docs if d["number"] == "599" and d["date"] == "1982-11-09"]
    assert fire_education["publication_date"] == "1982-11-10"
    assert fire_education["availability"] == "metadata_only"
    assert fire_education["metadata_only_reason"] == "article_6_item_ii_absent_from_publisher_edition"
    assert not fire_education["articles"]
    fund, = [d for d in docs if d["number"] == "600" and d["date"] == "1982-11-12"]
    assert fund["consolidated"]
    assert fund["publication_date"] == "1982-11-16"
    assert [a["number"] for a in fund["articles"]] == list("123456789")
    assert "modernização" in fund["articles"][0]["text"]
    assert fund["articles"][0]["editorial_notes"] == ["Redação dada pela Lei 10167/2023"]
    assert all(marker in fund["articles"][2]["text"] for marker in ("§1º", "§2º", "§3º"))
    assert len(fund["articles"][2]["editorial_notes"]) == 3
    year_only = [d for d in docs if d["date"] is None]
    assert len(year_only) > 2000
    assert all(d["id"].endswith(d["publisher_id"]) and d["capture"]["role"] == "inventory"
               and d["articles"] == [] and d["availability"] == "metadata_only" for d in year_only)
    assert len({(d["number"], d["year"]) for d in year_only}) < len(year_only)
    assert len({d["source_url"].lower() for d in docs}) == len(docs)
    assert {"10387", "1", "2", "8", "9"} <= {doc["number"] for doc in docs}
    law = next(doc for doc in docs if doc["number"] == "215" and (doc.get("date") or "").startswith("1978-"))
    assert law["publication_date"] == law["commencement_date"] == "1978-12-14"
    assert law["retroactive_effects_from"] == "1974-12-01"

    from overlay.loader.corpus import corpus_document
    note = corpus_document(law)["articles"][0]["nota"]
    assert "Início de vigência do ato: 1978-12-14." in note
    assert "Efeitos retroativos declarados pelo ato: 1974-12-01." in note


def test_express_replacement_of_another_laws_article_is_not_a_fourth_article():
    m = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    corpus = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(corpus, m).documents
    law = next(d for d in docs if d["number"] == "14")
    assert [a["number"] for a in law["articles"]] == ["1", "2", "3"]
    assert "Art.11" in law["articles"][0]["text"]


def test_1978_promulgation_dates_and_cited_decree_article():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = {d["number"]: d for d in resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents}
    for number in ("183", "184", "185"):
        assert [a["number"] for a in docs[number]["articles"]] == ["1", "2"]
        assert "CLAUDIO MOACYR" not in docs[number]["articles"][1]["text"]
    assert "Art. 12 - O capital social" in docs["184"]["articles"][0]["text"]


def test_regular_weight_ordinals_and_quoted_replacement_articles():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = {d["number"]: d for d in resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents}
    for number, expected in [("37", ["1", "2"]), ("213", ["1", "2", "3", "4", "5"]), ("214", ["1", "2"])]:
        assert [article["number"] for article in docs[number]["articles"]] == expected
    wording = docs["214"]["articles"][0]["text"]
    assert "Art. 14" in wording and "Art. 15" in wording


def test_lei_73_preserves_printed_second_article_heading():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    articles = next(doc for doc in docs if doc["number"] == "73")["articles"]
    assert [article["number"] for article in articles] == ["1", "2", "3"]
    assert articles[1]["text"].startswith("At 2.º")
    assert "art. 43" in articles[1]["text"]


def test_conflicting_catalogue_dates_follow_the_heading_and_signature():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    root = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(root, manifest).documents
    expected = {"1": "1975-11-13", "3": "1975-11-24", "203": "1978-10-03"}
    for doc in docs:
        if doc["number"] in expected:
            assert doc["date"] == expected[doc["number"]]
            assert doc["id"].endswith(f':{doc["date"]};{doc["number"]}')


def test_budget_table_keeps_parenthetical_label_with_its_only_amount():
    from overlay.ingest.parsers.rj_estadual.tables import legal_text
    row = "<table><tr><td>RECEITAS DE AUTARQUIAS<br>(Excluídas as Transferências do Tesouro)</td><td>1.455.931.000</td></tr></table>"
    assert legal_text(row) == "RECEITAS DE AUTARQUIAS (Excluídas as Transferências do Tesouro) | 1.455.931.000"

def test_summarized_budgets_without_detailed_annexes_are_metadata_only():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    budgets = {d["number"]: d for d in docs if d["number"] in {"106", "176", "210", "375"}}
    assert set(budgets) == {"106", "176", "210", "375"}
    for d in budgets.values():
        assert d["availability"] == "metadata_only" and d["articles"] == [] and not d["text"]
        assert d["capture"]["sha256"] and d["metadata_only_reason"] == "missing_detailed_budget_annexes"


def test_law_179_preserves_entity_corrections_after_heading_list():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    articles = next(d["articles"] for d in docs if d["number"] == "179")
    assert [a["number"] for a in articles] == ["1", "2", "3"]
    assert "Casa da Mãe Pobre" in articles[0]["text"]
    assert "Izabel a Redentora" in articles[1]["text"]
    assert "revogadas as disposições em contrário" in articles[2]["text"]


def test_law_175_keeps_two_decree_law_amendments_in_their_parent_articles():
    import re
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law = next(d for d in docs if d["number"] == "175")
    articles = law["articles"]
    assert [a["number"] for a in articles] == ["1", "2", "3", "4", "5"]
    assert all(re.search(rf"Art\.\s*{n}\b", articles[0]["text"].replace("º", " ")) for n in range(5, 37))
    assert "Ao Conselho Penitenciário compete" in articles[3]["text"]
    assert "livramento condicional." in articles[3]["text"]
    assert " ".join(a["text"] for a in articles) in law["text"]


def test_law_116_uses_the_publishers_replacement_and_keeps_its_attribution():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law = next(d for d in docs if d["number"] == "116")
    first, second = law["articles"]
    assert [first["number"], second["number"]] == ["1", "2"]
    assert "Dia Estadual do Carteiro e dos Correios" in first["text"]
    assert first["editorial_notes"] == ["Nova redação dada pela Lei nº 4826/2006."]
    assert "a comemorar-se" not in law["text"]
    assert first["history"] == "verified"
    original, replacement = first["versions"]
    assert original["effective_from"] == "1977-01-25"
    assert original["effective_to"] == "2006-08-21"
    assert replacement["effective_from"] == "2006-08-22"
    assert replacement["text"] == first["text"]
    assert second["history"] == "unavailable"


def test_noise_law_preserves_added_article_and_amended_threshold():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law = next(d for d in docs if d["number"] == "126")
    articles = {a["number"]: a for a in law["articles"]}
    assert list(articles) == [*map(str, range(1, 10)), "9-A", "10"]
    assert "55 decibéis" in articles["3"]["text"]
    assert "independentemente de medição" not in articles["3"]["text"]
    assert "cada Município" in articles["9-A"]["text"]
    assert "DAS DISPOSIÇÕES GERAIS" in articles["9-A"]["title_path"]
    assert "6410/2013" in articles["9-A"]["editorial_notes"][0]


def test_assembly_dateline_variants_end_the_final_provision():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    acts = {d["number"]: d for d in docs if d["number"] in {"146", "148"}}
    assert set(acts) == {"146", "148"}
    for law in acts.values():
        assert [a["number"] for a in law["articles"]] == ["1", "2"]
        assert law["articles"][-1]["text"].endswith("revogadas as disposições em contrário.")
        assert "MOACYR" in law["text"]


def test_amending_laws_keep_replacement_articles_inside_the_parent_provisions():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    by_number = {doc["number"]: doc for doc in docs}
    for number, targets in {
        "55": [(1, 2, 3), ()],
        "96": [(8, 48), (274,), ()],
        "144": [(3,), (3,), ()],
        "149": [(204, 216, 230), (209,), (216, 217), (), ()],
        "150": [(20,), ()],
        "155": [(1, 2, 3), ()],
        "163": [(76,), (), ()],
        "153": [(5,), (5,), (), ()],
    }.items():
        doc = by_number[number]
        for i, (article, nested) in enumerate(zip(doc["articles"], targets, strict=True), 1):
            assert article["number"] == str(i)
            for target in nested:
                assert f"Art. {target}" in article["text"]
        assert " ".join(a["text"] for a in doc["articles"]) in doc["text"]


def test_court_staffing_amendment_keeps_quoted_articles_and_table_rows():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "138"]
    articles = law["articles"]
    assert [a["number"] for a in articles] == ["1", "2", "3", "4"]
    assert all(label in articles[0]["text"] for label in ("Art. 3º", "Art. 6º", "Art. 13"))
    assert "DAS-6 | Diretor de Divisão | 11 | 10" in articles[2]["text"]
    assert "DAS-6 | Assistente de Conselheiro | 32 | 33" in articles[2]["text"]


def test_law_227_discloses_the_different_year_printed_beside_the_signature():
    from overlay.loader.corpus import corpus_document
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "227"]
    assert law["date"] == "1979-01-05" and law["date_source"] == "publisher_heading"
    assert law["printed_signature_date"] == "1978-01-05"
    exported = corpus_document(law)["articles"]
    assert [article["num"] for article in exported] == ["1", "2"]
    assert all(law["publisher_edition_note"] in article["nota"] for article in exported)


def test_law_233_keeps_the_amended_contribution_rule_under_article_one():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "233"]
    first, last = law["articles"]
    assert first["number"] == "1" and "Art.11" in first["text"]
    assert "30 (trinta) dias do término do mandato" in first["text"]
    assert last["number"] == "2" and "data de sua publicação" in last["text"]


def test_law_235_retains_each_metropolitan_council_amendment():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "235"]
    first, second, third = law["articles"]
    assert "Conselho Consultivo da Região Metropolitana" in first["text"]
    assert "lista tríplice organizada pelo Prefeito" in second["text"]
    assert "coincidirá com o do Governador" in second["text"]
    assert "data de sua publicação" in third["text"]


def test_law_238_keeps_the_budget_caput_and_surviving_paragraphs():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "238"]
    assert [article["number"] for article in law["articles"]] == list("123456")
    text = law["articles"][4]["text"]
    assert "O reforço das dotações" in text and "Parágrafos revogados pela Lei 271/79" in text
    assert "§ 1º" not in text and "§ 4º" not in text
    assert "§ 5º" in text and "§ 6º" in text
    repealer, = [doc for doc in docs if doc["number"] == "271"]
    prior, current = law["articles"][4]["versions"]
    assert (prior["effective_from"], prior["effective_to"]) == ("1979-05-02", "1979-11-14")
    assert all(f"§ {i}º" in prior["text"] for i in range(1, 7))
    assert "revogados pela Lei 271" not in prior["text"]
    assert current["effective_from"] == "1979-11-15" and current["amended_by"] == repealer["id"]
    repeal, salaries, commencement = repealer["articles"]
    assert "§§ 1º, 2º, 3º e 4º do art. 5º da Lei nº 238" in repeal["text"]
    assert "1º de dezembro" in salaries["text"] and "data de sua publicação" in commencement["text"]


def test_law_245_retains_all_commissioned_posts_after_the_signature():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "245"]
    assert [article["number"] for article in law["articles"]] == ["1", "2", "3", "anexo"]
    assert law["text"].endswith(law["articles"][-1]["text"])
    assert law["text"].endswith(
        "ANEXO SÍMBOLO | DENOMINAÇÃO | NÚMERO DE CARGOS "
        "DAS-9 | Chefe de Gabinete | 1 DAS-7 | Assessor | 1 DAS-6 | Assistente | 2"
    )


def test_law_249_keeps_the_budget_table_and_its_condition_in_the_quoted_article():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "249"]
    budget, commencement = law["articles"]
    assert "PROJETO | APLICAÇÃO PROGRAMADA | ELEMENTO | FONTE | VALOR EM CR$" in budget["text"]
    assert "população atingida pelas enchentes | 3132.00 | 13 | 4.209.000" in budget["text"]
    assert "| 200.000.000 Parágrafo único" in budget["text"]
    assert "ao efetivo recebimento dos recursos financeiros" in budget["text"]
    assert commencement["number"] == "2" and "data de sua publicação" in commencement["text"]


def test_july_1979_datelines_preserve_the_publishers_two_distinct_conflicts():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    corrected, = [doc for doc in docs if doc["number"] == "252"]
    assert corrected["catalogue_date"] == "1979-06-06"
    assert corrected["date"] == "1979-07-06" and corrected["id"].endswith(":1979-07-06;252")
    disputed, = [doc for doc in docs if doc["number"] == "254"]
    assert disputed["date"] == "1979-06-26" and disputed["printed_signature_date"] == "1979-07-26"
    assert "promulgação e a assinatura" in disputed["publisher_edition_note"]


def test_law_250_publisher_edition_skips_article_eight():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "250"]
    assert law["availability"] == "metadata_only"
    assert law["metadata_only_reason"] == "article_8_absent_from_publisher_edition"
    assert law["articles"] == [] and law["capture"]["role"] == "act_record"


def test_law_255_requires_both_pay_tables_named_by_article_three():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "255"]
    assert law["availability"] == "metadata_only" and law["articles"] == []
    assert law["metadata_only_reason"] == "missing_pay_tables_i_and_ii"


def test_law_256_retains_the_amended_edition_for_table_review():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "256"]
    assert law["availability"] == "metadata_only" and law["articles"] == []
    assert law["metadata_only_reason"] == "amended_text_and_annex_tables_require_review"
    assert law["capture"]["role"] == "act_record"


def test_law_263_preserves_conflicting_printed_headcounts():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "263"]
    first = law["articles"][0]["text"]
    assert "27 (vinte e cinco)" in first and "136 (cento e trinta e seis)" in first
    assert "O total impresso é 136" in law["publisher_edition_note"]


def test_judiciary_code_amendments_and_district_schedule_stay_in_article_one():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import JUDICIARY_CODE_272, extract

    blobs = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    _, number, date, articles, _, _ = extract(gzip.decompress((blobs / (JUDICIARY_CODE_272 + ".gz")).read_bytes()))
    assert (number, date) == ("272", "1979-11-07")
    assert [a["number"] for a in articles] == list(map(str, range(1, 22)))
    assert "Art. 262" in articles[0]["text"]
    assert "QUADRO ANEXO" in articles[0]["text"]
    assert "Miguel Pereira" in articles[0]["text"]
    assert articles[1]["text"].startswith("Art. 2ª")


def test_budget_for_1980_uses_signed_date_and_discloses_missing_annexes():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "277"]
    assert law["date"] == "1979-11-26" and law["id"].endswith("1979-11-26;277")
    investment, = [doc for doc in docs if doc["number"] == "278"]
    assert investment["date"] == "1979-11-26"
    assert investment["availability"] == "metadata_only"
    assert investment["metadata_only_reason"] == "missing_investment_budget_annexes"
    assert investment["status"] == "revoked"
    assert law["catalogue_date"] == "1979-12-26"
    assert law["date_source"] == "signed_original"
    assert law["availability"] == "metadata_only"
    assert law["metadata_only_reason"] == "missing_detailed_budget_annexes"
    assert not law.get("articles")


def test_annexes_of_referenced_acts_and_missing_table_of_law_289():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    by_number = {doc["number"]: doc for doc in docs}
    pay, amendment, fees = (by_number[n] for n in ("286", "289", "290"))
    assert pay["availability"] == fees["availability"] == "full_text"
    assert "anexo do mesmo diploma legal" in pay["articles"][0]["text"]
    assert amendment["availability"] == "metadata_only"
    assert amendment["metadata_only_reason"] == "missing_table_ii"
    assert [article["number"] for article in fees["articles"]] == ["1", "2"]
    assert "§ 2º" in fees["articles"][0]["text"]


def test_council_replacements_and_publisher_amendment_notes():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    by_number = {doc["number"]: doc for doc in docs}
    contest, councils, pensions = (by_number[n] for n in ("283", "284", "285"))
    assert contest["consolidated"] and len(contest["articles"]) == 6
    first = contest["articles"][0]
    assert "Parágrafo único" in first["text"] and "Lei 413/81" not in first["text"]
    assert "Lei 413/81" in first["editorial_notes"][0]
    assert [a["number"] for a in councils["articles"]] == ["1", "2", "3", "4"]
    for article in councils["articles"][:2]:
        assert "Art. 3º" in article["text"] and "Art. 5º" in article["text"]
    assert pensions["availability"] == "metadata_only"
    assert pensions["metadata_only_reason"] == "pension_amendment_versions_require_review"


def test_funarj_consolidation_preserves_the_museum_property_exception():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = [doc for doc in docs if doc["number"] == "291"]
    assert law["consolidated"] and law["availability"] == "full_text"
    assert [a["number"] for a in law["articles"]] == list(map(str, range(1, 11)))
    first = law["articles"][0]
    assert "Fundação de Artes do Estado do Rio de Janeiro" in first["text"]
    assert "Centro de Arte e Criatividade Infanto-Juvenil" not in first["text"]
    assert first["editorial_notes"] == [
        "Alteração feita pelo artigo 3º da Lei 310/80",
        "Nova redação dada pelo art. 1º da Lei 310/80",
    ]
    third = law["articles"][2]["text"]
    assert "Fica excluído da transferência" in third and "Parágrafo Único" in third
    amendment, = [doc for doc in docs if doc["number"] == "310"]
    prior, revised = law["articles"][2]["versions"]
    assert (prior["effective_from"], prior["effective_to"]) == ("1979-12-11", "1980-03-26")
    assert "5 - Museu de Artes e Tradições Populares;" in prior["text"]
    assert "Fica excluído da transferência" not in prior["text"]
    assert revised["effective_from"] == "1980-03-27" and revised["amended_by"] == amendment["id"]
    assert amendment["articles"][1]["text"].split(" - ", 1)[1] in revised["text"]
    assert "data de sua publicação" in amendment["articles"][3]["text"]


def test_assembly_public_utility_editions_across_the_1979_year_boundary():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    by_number = {doc["number"]: doc for doc in docs}
    for number in range(292, 298):
        doc = by_number[str(number)]
        assert [article["number"] for article in doc["articles"]] == ["1", "2"]
        assert "PASCHOAL CITTADINO" not in doc["articles"][1]["text"]
    assert by_number["293"]["date"] == "1979-12-28"
    assert "WOMEN’S CLUBE" in by_number["293"]["articles"][0]["text"]
    assert by_number["294"]["date"] == "1980-01-07"


def test_1980_pay_tables_and_distinct_metro_authorizations():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    laws = {doc["number"]: doc for doc in docs}
    pay, credit, shares = (laws[n]["articles"] for n in ("307", "308", "309"))
    assert [a["number"] for a in pay] == list(map(str, range(1, 14)))
    assert "serão publicadas" in pay[8]["text"]
    assert "US$110 milhões" in credit[0]["text"]
    assert "integralização do Capital Social" in credit[1]["text"]
    assert "as ações de sua propriedade" in shares[0]["text"]
    assert "operação do sistema metroviário" in shares[1]["text"]


def test_police_staffing_table_stays_with_its_amending_article():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = (doc for doc in docs if doc["number"] == "312")
    first, second = law["articles"]
    assert [first["number"], second["number"]] == ["1", "2"]
    for provision in ("Art. 9º", "Coronel PM Médico", "Capitão PM Médico", "Quadro Suplementar"):
        assert provision in first["text"]
    assert "data de sua publicação" in second["text"]


def test_ipalerj_mixed_editions_stay_metadata_only():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    laws = {doc["number"]: doc for doc in docs}
    pension = laws["320"]
    assert pension["availability"] == "metadata_only"
    assert pension["metadata_only_reason"] == "pension_amendment_versions_require_review"
    assert not pension["articles"]
    for number in ("319", "321"):
        assert [article["number"] for article in laws[number]["articles"]] == ["1", "2"]


def test_ugah_name_and_military_statute_quotations_preserve_outer_articles():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    laws = {doc["number"]: doc for doc in docs}
    for number in ("322", "323"):
        assert [a["number"] for a in laws[number]["articles"]] == ["1", "2"]
        assert "data de sua publicação" in laws[number]["articles"][1]["text"]
    assert "UGAH" in laws["322"]["articles"][0]["text"]
    for provision in ("Art. 91", "Art. 92", "30 (trinta) anos"):
        assert provision in laws["323"]["articles"][0]["text"]
    assert laws["324"]["date"] == "1980-06-18"
    assert "18 de junho de 1990" in laws["324"]["text"]


def test_planhap_guarantee_remains_in_the_consolidated_edition():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = (doc for doc in docs if doc["number"] == "318")
    assert law["consolidated"]
    assert [a["number"] for a in law["articles"]] == ["1", "2", "3", "4"]
    first = law["articles"][0]
    assert "Em garantia dos empréstimos" in first["text"]
    assert "Parágrafo acrescentado" not in first["text"]
    assert first["editorial_notes"] == ["Parágrafo acrescentado pelo artigo 2º da Lei nº 540/82"]


def test_single_article_amends_the_medical_residency_rule():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    laws = {doc["number"]: doc for doc in docs}
    amendment, = laws["326"]["articles"]
    assert amendment["number"] == "único"
    wording = amendment["text"].split("seguinte redação: ", 1)[1]
    assert wording.startswith("A remuneração") and wording.endswith("anos.")
    target = laws["239"]["articles"][1]
    assert laws["239"]["consolidated"] and wording in target["text"]
    assert "§ 2º" in target["text"]
    assert "Nova redação" not in target["text"]
    assert target["editorial_notes"] == ["Nova redação dada pelo artigo único da Lei 326/80"]


def test_tax_amendment_review_and_rubber_program_credit():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    laws = {doc["number"]: doc for doc in docs}
    assert laws["288"]["metadata_only_reason"] == "tax_amendment_target_requires_review"
    assert not laws["288"]["articles"]
    appropriations, funding, commencement = laws["327"]["articles"]
    for amount in ("1.916.240,00", "600.000,00", "1.226.240,00", "90.000,00"):
        assert amount in appropriations["text"]
    assert "Convênio nº 03/80" in funding["text"]
    assert "data de sua publicação" in commencement["text"]


def test_road_tax_credit_keeps_dotted_ordinal_on_commencement():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = (doc for doc in docs if doc["number"] == "328")
    repeal, credit, commencement = law["articles"]
    assert "art. 1º do Decreto-Lei nº 40" in repeal["text"]
    assert "Cr$ 930.000.000,00" in credit["text"]
    assert commencement["number"] == "3"
    assert commencement["text"].startswith("Art. 3º. - Esta Lei entrará em vigor")


def test_police_gratuities_preserve_retroactivity_and_edition_conflict():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    laws = {doc["number"]: doc for doc in docs}
    articles = laws["329"]["articles"]
    assert [a["number"] for a in articles] == ["1", "2", "3", "4"]
    assert "Art. 78" in articles[1]["text"]
    assert "produzindo seus efeitos a partir de 1º de março de 1980" in articles[3]["text"]
    civil = laws["330"]
    assert civil["date"] == "1980-06-30" and civil["catalogue_date"] == "1980-07-30"
    assert civil["metadata_only_reason"] == "police_gratuity_versions_require_review"
    assert not civil["articles"]


def test_assembly_designations_preserve_three_distinct_printed_dates():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    for number in ("331", "334"):
        law, = (doc for doc in docs if doc["number"] == number)
        assert law["date"] == "1980-06-30" and law["id"].endswith(f":1980-06-30;{number}")
        assert law["date_source"] == "publisher_heading"
        assert law["printed_signature_date"] == "1980-07-03"
        assert law["catalogue_date"] == "1980-07-30"


def test_former_state_hospital_designation_stays_in_amending_article():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    laws = {doc["number"]: doc for doc in docs}
    first, second = laws["339"]["articles"]
    assert [first["number"], second["number"]] == ["1", "2"]
    assert "lei nº 7221" in first["text"] and "Associação Hospitalar Armando Vidal" in first["text"]
    assert "São Fidélis" in first["text"] and "data de sua publicação" in second["text"]
    privileges = laws["342"]["articles"][1]
    assert privileges["number"] == "2" and "prerrogativas e imunidade" in privileges["text"]


def test_undated_governor_signature_ends_the_excursionist_law():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = (doc for doc in docs if doc["number"] == "345")
    first, second = law["articles"]
    assert law["date"] == "1980-08-19"
    assert "CENTRO EXCURSIONISTA BRASILEIRO" in first["text"]
    assert second["text"].endswith("revogadas as disposições em contrário.")
    assert "CHAGAS FREITAS" in law["text"]


def test_spaced_number_mark_preserves_lins_imperial_identity():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = (doc for doc in docs if doc["number"] == "349")
    assert law["id"].endswith(":1980-09-04;349")
    designation, commencement = law["articles"]
    assert "ESCOLA DE SAMBA LINS IMPERIAL" in designation["text"]
    assert "data de sua publicação" in commencement["text"]


def test_school_enrollment_priority_keeps_the_publishers_replacement():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law, = (doc for doc in docs if doc["number"] == "362")
    first, second = law["articles"]
    assert law["consolidated"] and "aos paraplégicos" in law["text"]
    assert "aos paraplégicos" not in first["text"] and "às pessoas deficientes" in first["text"]
    assert first["editorial_notes"] == ["Nova redação dada pela Lei nº 623/1982."]
    assert second["number"] == "2" and "data de sua publicação" in second["text"]


def test_tax_settlement_edition_keeps_replacement_and_following_paragraphs():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law = next(doc for doc in docs if doc["number"] == "368")
    assert law["consolidated"] and len(law["articles"]) == 13
    first, third = law["articles"][0], law["articles"][2]
    assert "bens móveis ou imóveis" in first["text"] and "§ 8º" in first["text"]
    assert "até 31 de dezembro de 1980" not in first["text"]
    assert third["text"].startswith("Art. 3º - O requerimento do interessado deverá")
    assert "§ 3º" in third["text"] and "corrente exercício" not in third["text"]
    assert first["editorial_notes"] == third["editorial_notes"] == ["Nova redação dada pela Lei nº 555/1982."]


def test_tax_code_quotations_remain_inside_the_amending_articles():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law = next(doc for doc in docs if doc["number"] == "372")
    assert [a["number"] for a in law["articles"]] == ["1", "2", "3"]
    first, second, third = law["articles"]
    assert "Art. 192 -" in first["text"] and "§ 4º" in first["text"]
    assert "Art. 257 -" in second["text"] and "Parágrafo único" in second["text"]
    assert "entrará em vigor" in third["text"]


def test_state_pay_ceiling_preserves_the_assembly_repeal_notice():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law = next(doc for doc in docs if doc["number"] == "374")
    assert law["consolidated"]
    assert [article["number"] for article in law["articles"]] == [str(n) for n in range(1, 10)]
    assert law["articles"][4]["text"] == "Art. 5º - Artigo e parágrafos revogados pelo artigo 4º da Lei 619/82"
    assert law["articles"][3]["text"].endswith("art. 1º.")


def test_investment_budget_1981_1983_reports_missing_annexes_and_conflicting_dates():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    budget = next(doc for doc in docs if doc["number"] == "376")
    assert budget["date"] == "1980-11-27"
    assert budget["printed_signature_date"] == "1980-11-20"
    assert "publicação em 21 de novembro" in budget["publisher_edition_note"]
    assert "publication_date" not in budget
    assert budget["metadata_only_reason"] == "missing_investment_budget_annexes"
    assert budget["availability"] == "metadata_only" and not budget.get("articles")


def test_council_amendments_and_revised_property_description():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = {d["number"]: d for d in resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents}
    education, culture, transition, commencement = docs["378"]["articles"]
    assert [a["number"] for a in (education, culture, transition, commencement)] == ["1", "2", "3", "4"]
    assert "Art. 3º - O Conselho Estadual de Educação" in education["text"]
    assert "Art. 3º - O Conselho Estadual de Cultura" in culture["text"]
    assert transition["text"].startswith("Art. 3º - Os atuais membros")
    property_law = docs["379"]
    first = property_law["articles"][0]
    assert property_law["consolidated"] and "868, 00m2" in first["text"]
    assert "628,00m2" not in first["text"]
    assert first["editorial_notes"] == ["Nova redação dada pela Lei nº 454/1981."]


def test_tax_fee_schedule_and_quoted_tax_code_provisions():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law = next(doc for doc in docs if doc["number"] == "383")
    schedule, amendments, commencement = law["articles"]
    assert [a["number"] for a in law["articles"]] == ["1", "2", "3"]
    assert "SERVIÇOS GERAIS" in schedule["text"]
    assert "Art. 112" in amendments["text"] and "Art. 136" in amendments["text"]
    assert "entrará em vigor" in commencement["text"]


def test_laws_386_and_454_keep_quoted_provisions_inside_article_one():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    editions = [
        ("dd3f769d6840bc2ea70061251d37314ecefe3126cdbc3b8beba78ec5445995e0", "386", "Mesmo que seja outra a autoria"),
        ("94e72b83515494749a1f4dc3e7294f60f3a81467edca74a34b267849872db50c", "454", "Fica o Poder Executivo autorizado a permutar"),
    ]
    for digest, expected_number, quotation in editions:
        _, number, _, articles, _, _ = extract(gzip.open(archive / (digest + ".gz")).read())
        assert number == expected_number
        assert [article["number"] for article in articles] == ["1", "2"]
        assert quotation in articles[0]["text"]
        assert "CHAGAS FREITAS" not in articles[1]["text"]


def test_457_preserves_quoted_provisions_and_458_requires_schedules():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    amendment = "74e0fe648d1d5df1d9f630b41d606b14eeef535b11a6564ed3c865505e9395b9"
    missing_schedules = "828d6eab2a77e70ef360c46c7980b127129a3c48584c22ad21608d773c192c10"
    _, number, _, articles, _, _ = extract(gzip.open(archive / (amendment + ".gz")).read())
    assert number == "457"
    assert [article["number"] for article in articles] == ["1", "2"]
    for excerpt in ("Regente da Banda de Música", "O ingresso no QOE", "O preenchimento das vagas"):
        assert excerpt in articles[0]["text"]

    _, number, _, articles, _, body = extract(gzip.open(archive / (missing_schedules + ".gz")).read())
    assert number == "458"
    assert articles == []
    assert body == ""


def test_law_455_indexes_inserted_articles_and_editorial_provenance():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    path = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    digest = "59936fe41166d86ae9a31e7a021d2077d1319a967fb6d68d7ff2efd400ab758c"
    _, number, _, articles, _, body = extract(gzip.open(path / (digest + ".gz")).read())
    assert number == "455"
    assert [a["number"] for a in articles] == ["1", "2", "3", "3-A", "3-B", *map(str, range(4, 11))]
    third, added_a, added_b = articles[2:5]
    assert third["text"].endswith("ao terceiro, a de ouro.")
    assert "automática pontuação" in added_a["text"]
    assert "listagem dos policiais civis" in added_b["text"]
    for added in (added_a, added_b):
        assert "Incluído pela" not in added["text"]
        assert added["editorial_notes"] == ["Incluído pela Lei 8593/2019."]
    assert body.count("Incluído pela Lei 8593/2019.") == 2


def test_laws_400_and_464_preserve_articles_and_centered_datelines():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    cases = [
        ("053a68e332c72a39124aec82f05d7fc14861a265590f3893c0c4779fabcc55b1",
         "400", "1981-01-05", "PASCHOAL CITTADINO", "Rio de Janeiro 6 de janeiro de 1981"),
        ("8fbf7f2badbc4455087a94b48d3dfcfd49e843d9b511d4b601b36081ca01306f",
         "464", "1981-10-20", "CHAGAS FREITAS", "Rio de Janeiro , 20 de outubro de 1981"),
    ]
    for digest, expected_number, expected_date, signer, dateline in cases:
        _, number, date, articles, _, body = extract(gzip.open(archive / (digest + ".gz")).read())
        assert (number, date) == (expected_number, expected_date)
        assert [article["number"] for article in articles] == ["1", "2"]
        assert signer not in articles[1]["text"]
        assert signer in body and dateline in body
        if number == "400":
            assert "promulga a lei nº 400, de 5 de janeiro de 1981" in body


def test_laws_385_and_395_preserve_enacted_article_boundaries():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    law385 = "c56e80f4cdd1ec8052b2663f41b831b9de58e64d96c97e068aa9692aa96599fc"
    law395 = "e6134cb3fb407fdac83a7c46eed7cbe0240cd3e856e2a80392ee4dd274a2bc56"
    _, number, _, articles, _, _ = extract(gzip.open(archive / (law385 + ".gz")).read())
    assert number == "385"
    assert [a["number"] for a in articles] == ["1", "2", "3"]
    assert "Art. 6º" in articles[0]["text"]
    assert "Recursos destinados ao PRODI" in articles[0]["text"]
    assert "240211623461103" in articles[1]["text"]
    assert "1º de janeiro de 1981" in articles[2]["text"]

    _, number, _, articles, _, body = extract(gzip.open(archive / (law395 + ".gz")).read())
    assert number == "395"
    assert [a["number"] for a in articles] == ["1", "2"]
    assert "ACADEMIA BRASILEIRA DE LITERATURA" in articles[0]["text"]
    assert "Art. -1º" in body


def test_law_466_keeps_centered_chapter_headings_outside_articles():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    path = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs/993c080b6907d8bbedee5abcf97d777676871d6420cbea481c8479bc011742bd.gz"
    _, number, _, articles, _, body = extract(gzip.open(path).read())
    assert number == "466"
    assert [a["number"] for a in articles] == list(map(str, range(1, 19)))
    for preceding, heading in ((7, "CAPÍTULO IV"), (14, "CAPÍTULO VII")):
        assert heading in body
        assert heading not in articles[preceding - 1]["text"]
    assert "Do Licenciamento" in body
    assert "Do Licenciamento" not in articles[6]["text"]


def test_law_390_indexes_only_consolidated_provisions_with_attribution():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    digest = "40bc94dbc3b61082a8574de9f81298a28007436472272eb3e0903c10e9e07ba2"
    _, number, _, articles, _, body = extract(gzip.open(archive / (digest + ".gz")).read())
    assert number == "390"
    assert [a["number"] for a in articles] == ["1", "2", "2-A", "3"]
    first, second, inserted, _ = articles
    assert "Fica instituído o Dia do Ex-Combatente" not in body
    assert "Dia dos Eméritos Combatentes" in first["text"]
    assert first["editorial_notes"] == ["Redação dada pela Lei 10398/2024"]
    assert "Durante a semana" not in second["text"]
    assert "Durante a semana" in inserted["text"]
    assert "Monumento aos Mortos da Segunda Guerra Mundial" in inserted["text"]
    assert inserted["editorial_notes"] == ["Art. 2ª-A incluído pela Lei 10398/2024"]


def test_law_467_keeps_quoted_age_limits_in_article_one():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    digest = "03beaa25851733aaa400cccf74bd4b0a720dd1db969a092845123e500f028b47"
    _, number, date, articles, _, body = extract(gzip.open(archive / (digest + ".gz")).read())
    assert (number, date) == ("467", "1981-10-23")
    assert [a["number"] for a in articles] == ["1", "2"]
    assert "Art. 96 - ..." in articles[0]["text"]
    assert "Em qualquer posto" in articles[0]["text"]
    assert "Cabo PM e Soldado PM" in articles[0]["text"]
    assert "1º de junho de 1981" in articles[1]["text"]
    assert "21 de Outubro de 1981" in body


def test_law_382_keeps_consolidated_articles_and_staffing_annex():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    digest = "69aa846b278394bafd6918f1610b4603583769b4e7dc7701b1bec30b831ca1c5"
    _, number, date, articles, _, body = extract(gzip.open(archive / (digest + ".gz")).read())
    assert (number, date) == ("382", "1980-12-01")
    assert [a["number"] for a in articles] == [*map(str, range(1, 33)), "anexo"]
    assert "20 (vinte)" in articles[8]["text"]
    assert "artigo 26 da Lei 1103/86" in articles[8]["editorial_notes"][0]
    assert "II - (Revogado)" in articles[22]["text"]
    assert "artigo 221 da Lei Complementar 28/82" in articles[22]["editorial_notes"][0]
    assert "bacharel" in articles[29]["text"].lower()
    assert "artigo 27 da Lei 1103/86" in articles[29]["editorial_notes"][0]
    assert "ANEXO I" not in articles[31]["text"]
    assert "Procurador 20" in articles[32]["text"]
    assert "artigo 28 da Lei 1103/86" in articles[32]["editorial_notes"][0]
    assert "26 de dezembro de 1980" in body


def test_1982_budget_and_investments_require_their_printed_annexes():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    for expected_number, digest in (
        ("477", "afe63c331f9f55be1746dffedd15eb4790f9d8ddd3a3b96a8a20171c1b7eaac6"),
        ("478", "4c77f5b190062ea0b0cbee6ca085935018b607146022b3b057b71aa563d784d9"),
    ):
        _, number, date, articles, label, body = extract(gzip.open(archive / (digest + ".gz")).read())
        assert (number, date, label) == (expected_number, "1981-11-12", "Revogado")
        assert articles == [] and body == ""


def test_476_requires_readable_staffing_count_and_484_keeps_quoted_clause():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    staffing = "1710a765f45e8100366b1627c2c997a30c6043ca92332966d8b0e8d2baba808d"
    amendment = "5308c223a447831937d6b375f553ae65a34db2b14bdf69c35056d2c7ad3bed72"
    _, number, _, articles, _, body = extract(gzip.open(archive / (staffing + ".gz")).read())
    assert number == "476" and articles == [] and body == ""

    _, number, _, articles, _, _ = extract(gzip.open(archive / (amendment + ".gz")).read())
    assert number == "484"
    assert [a["number"] for a in articles] == ["1", "2"]
    assert "Art. 11 - ..." in articles[0]["text"]
    assert "fundações instituídas pelo Poder Público Estadual" in articles[0]["text"]


def test_law_489_preserves_quoted_court_cost_amendment_inside_article_one():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    digest = "a6d0bf1896daa12d09a818699510b40e7d1ceff199e79dde4a0c33730a283b6b"
    _, number, _, articles, _, _ = extract(gzip.open(archive / (digest + ".gz")).read())
    assert number == "489"
    assert [a["number"] for a in articles] == ["1", "2"]
    assert "Art. 10 - ..." in articles[0]["text"]
    assert "8 centésimos (0,08)" in articles[0]["text"]
    assert "2 centésimos (0,02)" in articles[0]["text"]
    assert "Mútua dos Magistrados" in articles[0]["text"]


def test_unquoted_additions_and_replacements_stay_inside_the_amending_article():
    import gzip
    import pytest

    from overlay.ingest.parsers.rj_estadual.parser import extract

    captures = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    for digest, number, cited, count, nested_text in [
        ("6659682a4cb9ec5d26cc7b29510e186a665720ab8531a6801a08804da230ef03", "490", "19", 2, "Inciso VIII - sem vencimentos"),
        ("6a0eee3fd824280b486a9332abd08daa862e457ed62c13576ceddeffaa9ae1cc", "494", "12", 2, "48 (quarenta e oito)"),
        ("39a9bc7240814e2d1c1b195f883c319c9463ec1e04cbf981fd92a8f54e4f520f", "495", "260", 3, "restante do período"),
    ]:
        raw = gzip.decompress((captures / f"{digest}.gz").read_bytes())
        _, act, date, articles, _, text = extract(raw)
        assert act == number and date.startswith("1981-11-")
        assert [article["number"] for article in articles] == [str(i) for i in range(1, count + 1)]
        assert f"Art. {cited} -" in articles[0]["text"]
        assert nested_text in articles[0]["text"]
        assert " ".join(article["text"] for article in articles) in text

        uncited = raw.replace(f"Art. {cited} -".encode(), b"Art. 999 -", 1)
        assert uncited != raw
        with pytest.raises(ValueError, match="ambiguous ALERJ article boundaries"):
            extract(uncited)


def test_missing_replacement_cannot_hide_the_final_outer_article():
    import gzip
    import pytest
    from overlay.ingest.parsers.rj_estadual.parser import extract

    capture = (REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
               / "39a9bc7240814e2d1c1b195f883c319c9463ec1e04cbf981fd92a8f54e4f520f.gz")
    raw = gzip.decompress(capture.read_bytes()).replace(b"O art. 260 do ", b"O art. 2 do ")
    raw = b"\n".join(line for line in raw.splitlines() if not any(
        marker in line for marker in (b"Art. 260 -", b"Verificando-se vagas", b"Art. 3\xba -")
    ))
    with pytest.raises(ValueError, match="ambiguous ALERJ article boundaries"):
        extract(raw)


def test_land_discrimination_keeps_corrected_articles_and_gazette_notes():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    capture = (REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
               / "07a64627746f4bdb3516e1065a01bddae882f3f5cb83dbc897ca3db968527230.gz")
    _, number, date, articles, status, text = extract(gzip.decompress(capture.read_bytes()))
    assert (number, date, status) == ("508", "1981-12-03", "Em Vigor")
    assert [article["number"] for article in articles] == [str(n) for n in range(1, 28)]
    assert "confinância certa ou aproximada" in articles[2]["text"]
    assert "tomadas por termo" in articles[4]["text"]
    assert "Encontradas ocupações" in articles[8]["text"]
    assert "processo discriminatório judicial obedecerá" in articles[19]["text"]
    assert "preferência para a aquisição do lote" in articles[22]["text"]
    assert articles[0]["text"].endswith("administrativo ou judicial.")
    assert all(f"CAPÍTULO {label}" in text for label in ("I", "II", "III", "IV"))
    assert {article["number"]: [note.split()[-1] for note in article["editorial_notes"]]
            for article in articles if "editorial_notes" in article} == {
        "3": ["30/04/1982."], "5": ["05/05/1982."], "9": ["30/04/1982."],
        "14": ["30/04/1982."], "20": ["30/04/1982."], "21": ["30/04/1982."],
        "23": ["30/04/1982.", "30/04/1982."],
    }
    assert "Rio de Janeiro, 3 de dezembro de 1981." in text
    assert "confinência" not in text

    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    law = next(doc for doc in docs if doc["capture"]["sha256"] == capture.stem)
    assert law["publication_date"] == law["commencement_date"] == "1981-12-04"



def test_publication_date_is_drawn_from_a_unique_ficha_tecnica_cell():
    from overlay.ingest.parsers.rj_estadual.parser import technical_publication

    def page(rows):
        return ('<tr><td>Data de publicação</td><td>01/01/1900</td></tr>'
                '<a name="_Section2"></a><b>Ficha Técnica</b><table>' + rows + '</table>'
                '<a name="_Section3"></a>').encode("cp1252")

    def row(label, date):
        return f"<tr><td><b>{label}</b></td><td><font>{date}</font></td></tr>"

    publication = row("Data de publicação", "12/04/1981")
    veto = row("Data Publ. partes vetadas", "01/15/1982")
    assert technical_publication(page(publication + veto)) == "1981-12-04"
    assert technical_publication(page(veto)) is None
    assert technical_publication(page(publication + row("Data de publicação", "12/05/1981"))) is None
    assert technical_publication(page(row("Data de publicação", "31/12/1981"))) is None



def test_publication_commencement_ignores_qualified_and_nested_clauses():
    from overlay.ingest.parsers.commencement import publication_clause

    date = "1981-12-04"
    starts = "Art. 27 – Esta Lei entrará em vigor"
    direct = f"{starts} na data de sua publicação, revogadas as disposições em contrário."
    assert publication_clause([{"text": direct}], date) == {"commencement_date": date}
    financial = f"{starts} na data de sua publicação, produzindo efeitos financeiros a contar de 1º de dezembro de 1981."
    assert publication_clause([{"text": financial}], date) == {
        "commencement_date": date, "retroactive_effects_from": "1981-12-01",
    }
    assert publication_clause([{"text": financial.replace("1º de dezembro", "5 de dezembro")}], date) == {}
    for formula in ("em", "a partir de"):
        fixed = f"{starts} {formula} 1º de novembro de 1982, revogadas as disposições em contrário."
        assert publication_clause([{"text": fixed}], date) == {"commencement_date": "1982-11-01"}
    assert publication_clause([{"text": f"{starts} em 31 de novembro de 1982."}], date) == {}
    assert publication_clause([{"text": f"{starts} em 1º de novembro de 1979."}], date) == {}
    for text in (
        f"{starts} trinta dias após sua publicação.",
        direct.rstrip(".") + ", exceto o art. 1º.",
        "Art. 1º - O art. 27 passa a vigorar com a redação: " + direct,
    ):
        assert publication_clause([{"text": text}], date) == {}


def test_verified_publisher_alias_rejects_divergent_edition():
    import pytest
    from overlay.ingest.parsers.rj_estadual.identity import merge_verified_aliases
    from overlay.ingest.parsers.rj_estadual.parser import parse

    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975"
    editions = []
    for key in ("f432d58c97d3c1e403256583006d5f0d", "ac627f1f3535910003256583006d4389"):
        receipt = json.loads((archive / "receipts" / f"{key}.json").read_bytes())
        doc, = parse(archive / "blobs" / f"{receipt['sha256']}.gz",
                     {**manifest, "index_count_query": {"capture": receipt}})
        editions.append(doc)
    main, alias = editions
    for change in (
        {"articles": [{**alias["articles"][0], "text": "Different text"}, *alias["articles"][1:]]},
        {"retroactive_effects_from": "1981-01-01"},
        {"status": "revoked"},
    ):
        with pytest.raises(ValueError, match="alias disagrees"):
            merge_verified_aliases([main, {**alias, **change}])


def test_staffing_law_544_keeps_paragraph_boundary_and_staffing_schedules():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    digest = "ff9d94cc6384d9089f95b091786b8048e5386e48f4cd21b2be5360d62506df98"
    with gzip.open(archive / f"{digest}.gz", "rb") as capture:
        _, number, date, articles, _, text = extract(capture.read())

    assert (number, date) == ("544", "1982-05-05")
    assert [article["number"] for article in articles] == [str(n) for n in range(1, 15)]
    assert "Os Quadros Suplementares e Quadros Especiais" not in articles[1]["text"]
    assert articles[2]["text"].startswith("Art. 3º - Os Quadros Suplementares e Quadros Especiais")
    assert articles[0]["text"].count("§ 1º -") == 1
    assert "As promoções far-se ão" not in text
    assert "§ 1º - As promoções far-se-ão" in articles[1]["text"]
    assert "Nova redação dada pela Lei nº 794/1984" in articles[0]["text"]
    assert "com as vagas ocorridas" in articles[5]["text"]
    assert "o) Telefonista" in articles[6]["text"]
    assert "13 - Músico" in articles[7]["text"]
    assert "z) Vulcanizador" in articles[8]["text"]


def test_law_547_keeps_amended_tax_code_provisions_inside_article_1():
    import gzip
    import re
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    digest = "b125b92bf91f4ead58cd410711fb44ca239a7795f380237bd7ccb2eed9739d70"
    with gzip.open(archive / f"{digest}.gz", "rb") as capture:
        _, number, date, articles, _, _ = extract(capture.read())

    assert (number, date) == ("547", "1982-06-11")
    assert [article["number"] for article in articles] == ["1", "2", "3", "4"]
    assert re.findall(r"Art\. (\d+)", articles[0]["text"]) == [
        "1", "255", "256", "260", "263", "265", "266", "267", "268", "271",
    ]


def test_law_550_keeps_both_annexes_and_the_later_attribution():
    import gzip
    from overlay.ingest.parsers.rj_estadual.parser import extract

    archive = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    digest = "cfbb64f96b6dc8d144ced5af608fc3b2c8e2e10d358669fe202964dea3ee9d27"
    with gzip.open(archive / f"{digest}.gz", "rb") as capture:
        _, number, date, articles, _, _ = extract(capture.read())

    assert (number, date) == ("550", "1982-06-30")
    assert [article["number"] for article in articles] == [
        *map(str, range(1, 13)), "anexo-i", "anexo-ii",
    ]
    assert "Lei 699/83" not in articles[0]["text"]
    assert articles[0]["editorial_notes"] == [
        "Cargos serão extintos à medida que vagarem, de acordo com o art. 3º da Lei 699/83",
    ]
    assert "ANEXO I" not in articles[11]["text"]
    assert "Perito Criminal Auxiliar | Categoria Única | 79.442,00 | 51" in articles[12]["text"]
    assert "investigações necessárias à complementação dos exames periciais" in articles[13]["text"]


def test_judiciary_reorganization_keeps_six_amended_articles_in_article_two():
    import gzip

    from overlay.ingest.parsers.rj_estadual.parser import extract

    captures = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    raw = gzip.decompress(
        (captures / "f53f3648959030a0a02a8c5d70d08af9d69d81d20bcfb24c87748aedc6edc095.gz").read_bytes()
    )
    _, number, date, articles, _, _ = extract(raw)

    assert (number, date) == ("606", "1982-11-25")
    assert [article["number"] for article in articles] == ["1", "2", "3", "4", "5"]
    for amended_number in (17, 18, 31, 32, 33, 34):
        assert f"Art. {amended_number} -" in articles[1]["text"]


def test_development_program_amendments_keep_dotted_context_in_article_one():
    import gzip

    from overlay.ingest.parsers.rj_estadual.parser import extract

    captures = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    raw = gzip.decompress(
        (captures / "c55ee0bb3588fd5fad2fbbb0b5ae2fc9ea6ef8394cf1571a408536541d8b7875.gz").read_bytes()
    )
    _, number, date, articles, _, _ = extract(raw)

    assert (number, date) == ("609", "1982-11-25")
    assert [article["number"] for article in articles] == ["1", "2", "3"]
    assert all(label in articles[0]["text"] for label in ("Art. 6º", "Art. 1º", "Art. 2º", "PRODI", "PRODECOM"))
    assert "Cr$ 100.000.000,00" in articles[1]["text"]


def test_property_transfer_tax_amendments_stay_inside_article_one():
    import gzip

    from overlay.ingest.parsers.rj_estadual.parser import extract

    captures = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    raw = gzip.decompress(
        (captures / "c333e1b1ed8958590ec961cb76b69d84ce6f5010d0f2943e851adb5c18024501.gz").read_bytes()
    )
    _, number, date, articles, _, _ = extract(raw)

    assert (number, date) == ("615", "1982-11-30")
    assert [article["number"] for article in articles] == ["1", "2", "3"]
    assert all(f"Art. {number} -" in articles[0]["text"] for number in (83, 87, 99))
    assert "base de cálculo" in articles[0]["text"]


def test_tax_staff_law_keeps_published_wording_and_marks_article_one_revoked():
    import gzip

    from overlay.ingest.parsers.rj_estadual.parser import extract

    captures = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    raw = gzip.decompress(
        (captures / "88f61dafc4c0ebd878d26515717f2c14d8cfc8ecba3e1845813fbb8ff803d6be.gz").read_bytes()
    )
    _, number, date, articles, status, rendition = extract(raw)
    assert (number, date, status) == ("619", "1982-12-02", "Em Vigor")
    assert [article["number"] for article in articles] == ["1", "2", "3", "4", "5"]
    assert articles[0]["text"] == "Art. 1º - (Revogado)"
    assert articles[0]["editorial_notes"] == ["Revogado pela Lei 2565/96"]
    assert "será computado o tempo de exercício" in rendition


def test_fire_service_fund_preserves_consolidated_and_historical_wording():
    import gzip

    from overlay.ingest.parsers.rj_estadual.parser import extract

    path = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    raw = gzip.decompress(
        (path / "ffaa2333755e0ec099d89083129d4b66eacafb3b3236657c779719c13ed311ba.gz").read_bytes()
    )
    _, number, date, articles, status, rendition = extract(raw)
    assert (number, date, status) == ("622", "1982-12-02", "Em Vigor")
    assert [article["number"] for article in articles] == list("12345678")
    assert "Fica instituído" in articles[0]["text"]
    assert "IV - pagamento" in articles[0]["text"]
    assert len(articles[1]["editorial_notes"]) == 3
    assert articles[1]["editorial_notes"][-1] == "Parágrafo incluído pela pela Lei 10167/023"
    assert "somente poderá ser aplicado" in articles[5]["text"]
    assert "mercado aberto de capitais" in articles[5]["text"]
    assert "Nova redação dada pelo art. 5º da Lei 3347/99" in rendition


def test_paragraph_delimited_alerj_acts_preserve_their_outer_articles():
    import gzip

    from overlay.ingest.parsers.rj_estadual.parser import extract

    captures = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    cases = [
        ("10f3189ecb55b656d22364a5463b4551ca3f48bf077a1a426eb3bc820e463614", "623", "1234"),
        ("3ff98f5ebe22cca3249866e3bd6e2c06ae63f07419830ca006c5fac26ddaeb19", "624", "1234567"),
        ("5f4add4ca79ec14c8a6a635569d6f559d90421b5a84b1cfe045c313c1f633260", "625", "1234567"),
    ]
    for digest, expected, numbers in cases:
        raw = gzip.decompress((captures / f"{digest}.gz").read_bytes())
        _, number, _, articles, _, _ = extract(raw)
        assert number == expected
        assert [article["number"] for article in articles] == list(numbers)
        if number == "623":
            assert "Art. 1º - Fica assegurada" in articles[1]["text"]
            assert "Art. 146 -" in articles[2]["text"]
        else:
            assert "1º de janeiro de 1983" in articles[-1]["text"]


def test_meier_lodge_law_uses_replacement_article_without_losing_original():
    import gzip

    from overlay.ingest.parsers.rj_estadual.parser import extract

    captures = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    raw = gzip.decompress(
        (captures / "ab87684ffacdf1f2c7253dee41452e70e66c279cb3e0f68cbdc87cd95226815c.gz").read_bytes()
    )
    _, number, _, articles, _, rendition = extract(raw)
    assert number == "639"
    assert [article["number"] for article in articles] == ["1", "2"]
    assert articles[0]["text"] == "Art. 1º - É concedido o Título de Utilidade Pública a Loja Méier - AMORC, com sede neste Estado."
    assert articles[0]["editorial_notes"] == ["Nova redação dada pela Lei nº 693/1983."]
    assert "Art. 1º - É concedido o Título de Utilidade Pública a LOJA CAPÍTULO MÉIER-AMORC" in rendition


def test_prison_benefit_act_retains_quoted_amendments_and_veto():
    import gzip

    from overlay.ingest.parsers.rj_estadual.parser import extract

    captures = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975/blobs"
    raw = gzip.decompress(
        (captures / "1771c6bbe8d2f38d804580e5c6aa265c9c4b7bc5a20a90c0efe4c32caf5c073b.gz").read_bytes()
    )
    _, number, _, articles, _, _ = extract(raw)
    assert number == "660"
    assert [article["number"] for article in articles] == ["1", "2", "3", "4"]
    assert "Art. 13 -" in articles[0]["text"]
    assert "(VETADO)" in articles[0]["text"]
    assert "Art. 19 -" in articles[1]["text"]
