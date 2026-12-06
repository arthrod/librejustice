import gzip
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from overlay.ingest.parsers.sapl import records
from overlay.ingest.parsers.sapl.inventory import page_url


ROOT = Path(__file__).resolve().parents[5]


def captured(uf, identity):
    raw = gzip.decompress((ROOT / f"overlay/inventories/sapl/{uf}/1.json.gz").read_bytes())
    row = next(row for row in json.loads(raw)["results"] if row["id"] == identity)
    return row, hashlib.sha256(raw).hexdigest()


def normalize(uf, row, digest):
    manifest = dict(source_id=f"{uf}_estadual", jurisdiction=f"br.{uf}.estadual",
                    schema_version="1.1.0", licence_note="unverified")
    return records.normalize_record(uf, row, 1, digest, manifest)


class RecordTests(unittest.TestCase):
    def test_acre_scan_and_inventory_are_independently_traceable(self):
        row, digest = captured("ac", 2508)
        doc = normalize("ac", row, digest)
        self.assertEqual(doc["id"], "urn:jl:ac_estadual:sapl:2508")
        self.assertEqual(doc["availability"], "full_text")
        self.assertIn("11/04/2006 a 10/05/2006", doc["text"])
        self.assertIn("Complementar n. 39, de 29 de dezembro de 1993", doc["text"])
        self.assertIn("Solônidas Nascimento Maia", doc["text"])
        self.assertEqual(doc["articles"], [])
        self.assertEqual(doc["date"], "2006-04-20")
        self.assertEqual(doc["date_source"], "original_text")
        self.assertIsNone(doc["publisher_record"]["data"])
        self.assertEqual(doc["status"], "unknown")
        self.assertEqual(doc["capture"]["sha256"], "875e4c66b330162c191721daa4d63ab89cf6338108fce030398290583a90e25d")
        self.assertEqual(doc["inventory_page"], dict(number=1, url=page_url("ac", 1), sha256=digest))

    def test_ro_record_preserves_fields_and_missing_date(self):
        row, digest = captured("ro", 4105)
        row.update(metadata={"anexos": [{"url": "/arquivo/anexo.pdf"}]})
        doc = normalize("ro", row, digest)
        self.assertEqual(doc["id"], "urn:jl:ro_estadual:sapl:4105")
        self.assertEqual(doc["publisher_record"], row)
        self.assertEqual(doc["availability"], "metadata_only")
        self.assertEqual((doc["text"], doc["articles"], doc["status"]), ("", [], "unknown"))
        self.assertIsNone(doc["date"])
        self.assertEqual(doc["publication_date"], "1993-09-16")
        self.assertEqual(doc["capture"]["sha256"], digest)
        self.assertEqual(doc["fetched_at"], "unrecorded")

    def test_reject_mismatched_publisher_record_and_pdf(self):
        row, digest = captured("ac", 2508)
        with self.assertRaises(ValueError):
            normalize("ac", dict(row, link_detail_backend="/norma/999"), digest)
        changed = normalize("ac", dict(row, texto_integral="https://example.test/other.pdf"), digest)
        self.assertEqual((changed["availability"], changed["text"]), ("metadata_only", ""))
        self.assertEqual(changed["capture"]["sha256"], digest)
        corrected = normalize("ac", dict(row, ano=200), digest)
        self.assertEqual((corrected["id"], corrected["year"]), ("urn:jl:ac_estadual:sapl:2508", 200))
        self.assertIsNone(corrected["date"])
        with patch.object(records, "ACRE_PDF", Path(__file__)), self.assertRaises(ValueError):
            normalize("ac", row, digest)

    def test_acre_2096_preserves_malformed_publisher_year(self):
        # Acre bulk page 18 reports ano=200 alongside a March 2004 act date.
        row = {"id": 2096, "tipo": 8, "ano": 200, "numero": "20", "data": "2004-03-02",
               "__str__": "Resolução nº 20, de 02 de março de 2004", "link_detail_backend": "/norma/2096"}
        doc = normalize("ac", row, "a" * 64)
        self.assertEqual((doc["id"], doc["year"], doc["date"]),
                         ("urn:jl:ac_estadual:sapl:2096", 200, "2004-03-02"))

    def test_missing_publisher_number_remains_explicit_failure(self):
        row, digest = captured("ro", 4105)
        for number in (None, "", "  "):
            with self.subTest(number=number), self.assertRaisesRegex(ValueError, "number"):
                normalize("ro", dict(row, numero=number), digest)

    def test_bill_is_ineligible(self):
        row, digest = captured("ro", 4105)
        bill = dict(row, __str__="Projeto de Lei nº 99, de 1993")
        self.assertTrue(records.is_bill(bill))
        with self.assertRaises(ValueError):
            normalize("ro", bill, digest)


def test_amazonas_keeps_the_reviewed_survey_identity():
    import yaml
    manifest = yaml.safe_load((ROOT / "overlay/manifests/am_estadual.yaml").read_bytes())
    row = {"id": 15281, "ano": 2026, "numero": "8637", "__str__": "Lei Ordinária nº 8.637",
           "data": "2026-11-30", "link_detail_backend": "/norma/15281", "texto_integral": manifest["text_source"]}
    doc = records.normalize_record("am", row, 1, "a" * 64, manifest)
    assert doc["id"] in manifest["core_set"] and len(doc["articles"]) == 8
    assert doc["publisher_record"] == row


def test_acre_law_214_exports_both_budget_annexes():
    from overlay.loader.corpus import corpus_document
    root = ROOT / "overlay/inventories/sapl/ac"
    for page in root.glob("[0-9]*.json.gz"):
        raw = gzip.decompress(page.read_bytes())
        row = next((r for r in json.loads(raw)["results"] if r["id"] == 1196), None)
        if row:
            break
    doc = normalize("ac", row, hashlib.sha256(raw).hexdigest())
    passages = corpus_document(doc)["articles"]
    assert [p["num"] for p in passages] == ["1", "2", "3", "anexo-I", "anexo-II"]
    for p, heading in zip(passages[-2:], ["CRÉDITOS SUPLEMENTARES", "ANULAÇÕES"], strict=True):
        assert heading in p["versions"][0]["texte"]
        assert doc["source_url"] in p["nota"]


def test_acre_law_502_exports_the_whole_single_annex():
    from overlay.loader.corpus import corpus_document
    root = ROOT / "overlay/inventories/sapl/ac"
    for page in root.glob("[0-9]*.json.gz"):
        raw = gzip.decompress(page.read_bytes())
        row = next((r for r in json.loads(raw)["results"] if r["id"] == 1513), None)
        if row:
            break
    doc = normalize("ac", row, hashlib.sha256(raw).hexdigest())
    passages = corpus_document(doc)["articles"]
    assert [p["num"] for p in passages] == ["1", "2", "3", "anexo-unico"]
    assert doc["source_url"] in passages[-1]["nota"]
    assert all("disposição das colunas" not in p.get("nota", "") for p in passages[:-1])
    source = Path(records.__file__).with_name("ac_reviewed") / "1513.txt"
    annex = source.read_text().split("ANEXO ÚNICO", 1)[1]
    assert passages[-1]["versions"][0]["texte"] == ("ANEXO ÚNICO" + annex).strip()


def test_amazonas_transcriptions_require_matching_publisher_identity():
    for uid, page in [(6631, 91), (6815, 88)]:
        raw = gzip.decompress((ROOT / f"overlay/inventories/sapl/am/{page}.json.gz").read_bytes())
        row = next(r for r in json.loads(raw)["results"] if r["id"] == uid)
        digest = hashlib.sha256(raw).hexdigest()
        doc = normalize("am", row, digest)
        assert doc["id"] == f"urn:jl:am_estadual:sapl:{uid}"
        assert [a["number"] for a in doc["articles"]] == ["1", "2"]
        assert normalize("am", dict(row, texto_integral=doc["source_url"]), digest)["text"] == doc["text"]
        for change in [dict(ano=2020), dict(tipo=7), dict(numero="0"), dict(data="2001-01-01"),
                       dict(texto_integral=doc["source_url"] + ".old")]:
            changed = normalize("am", dict(row, **change), digest)
            assert changed["availability"] == "metadata_only" and changed["articles"] == []


def test_metadata_reason_preserves_what_the_publisher_reported_about_the_original():
    row, digest = captured("ro", 4105)
    row.pop("texto_integral", None)
    for fields, status, reason in [
        ({}, "field_absent", "The publisher record omits the original text field."),
        ({"texto_integral": None}, "no_link", "The publisher catalogue lists no original text link."),
        ({"texto_integral": 14}, "invalid_value", "The publisher original text field is not a link."),
        ({"texto_integral": "https://example.test/a.pdf"}, "link_supplied",
         "The linked original has no verified text in this import."),
    ]:
        entry = {**row, **fields}
        assert records.original_link_status(entry) == status
        doc = normalize("ro", entry, digest)
        assert doc["metadata_only_reason"] == reason
        assert doc["capture"]["sha256"] == digest and doc["articles"] == []


def test_libermorro_signature_and_publication_are_separate_from_the_sapl_date():
    row = dict(id=1870, numero="15", ano=1963, data="1963-06-20", tipo=1)
    from overlay.ingest.parsers.sapl.am_legisla import apply_reviewed_edition

    doc = dict(publisher_record=row, metadata_only_reason="no_link")
    apply_reviewed_edition(doc)
    assert doc["date"] == "1963-06-19" and "19 DE JUNHO" in doc["title"]
    assert doc["publication_date"] == doc["catalogue_date"] == row["data"]
    assert "DOE de 20 de junho" in doc["publisher_edition_note"]
    changed = dict(publisher_record={**row, "numero": "150"}, availability="metadata_only")
    apply_reviewed_edition(changed)
    assert changed["availability"] == "metadata_only"


def test_amazonas_repeal_is_bound_to_the_target_identity_and_official_text():
    from overlay.ingest.parsers.sapl.am_legisla import apply_reviewed_edition
    row = dict(id=4083, numero="273", ano=1965, data="1965-08-24", tipo=1)
    doc = dict(publisher_record=row, availability="metadata_only", status="unknown")
    apply_reviewed_edition(doc)
    assert doc["status"] == "revoked" and doc["availability"] == "metadata_only"
    assert doc["status_evidence"]["effective_from"] == "1965-10-06"
    for key, value in (("id", 4084), ("numero", "274"), ("data", "1965-08-25"), ("tipo", 2)):
        other = dict(publisher_record={**row, key: value}, status="unknown")
        apply_reviewed_edition(other)
        assert other["status"] == "unknown"


def test_aseel_promulgation_and_publication_supersede_the_catalogue_dates():
    from overlay.ingest.parsers.sapl.am_legisla import apply_reviewed_edition
    row = dict(id=10693, tipo=1, numero="4971", ano=2019, data="2019-10-18",
               data_publicacao="2019-10-18")
    doc = dict(publisher_record=row, metadata_only_reason="unverified",
               publication_date=row["data_publicacao"])
    apply_reviewed_edition(doc)
    assert doc["catalogue_date"] == row["data"]
    assert doc["date"] == "2019-11-13" and doc["publication_date"] == "2019-11-28"
    assert "DOE de 28 de novembro de 2019" in doc["publisher_edition_note"]
    assert len(doc["articles"]) == 2 and "ASEEL" in doc["articles"][0]["text"]


def test_amazonas_fee_tables_keep_page_ranges_and_express_commencement():
    from overlay.ingest.parsers.sapl.am_fees import URL, apply_fee_facsimile
    row = dict(id=12944, tipo=1, numero="6646", ano=2023, data="2023-12-15", texto_integral=URL)
    doc = dict(publisher_record=row, availability="metadata_only", articles=[])
    apply_fee_facsimile(doc)
    assert doc["commencement_date"] == "2024-01-01" and doc["commencement_evidence"]["page"] == 9
    assert [(t["first_page"], t["last_page"]) for t in doc["facsimile"]["tables"]] == [
        (10, 11), (11, 11), (11, 12), (12, 13), (13, 15)]
    assert doc["availability"] == "full_text"
    assert [a["number"] for a in doc["articles"]] == [
        *map(str, range(1, 45)), "tabela-i", "tabela-ii", "tabela-iii", "tabela-iv", "tabela-v"]
    assert doc["articles"][43]["title_path"].endswith("CAPÍTULO V — DISPOSIÇÕES FINAIS")
    assert "265.639,60" in doc["articles"][45]["text"]
    assert "Tribunal Pleno." in doc["articles"][-1]["text"]
    pages = doc["facsimile"]["schedule_pages"]
    assert [page["page"] for page in pages] == list(range(10, 16))
    grids = [block["rows"] for page in pages for block in page["blocks"] if "rows" in block]
    assert sum(map(len, grids)) == 95
    assert [c["text"] for c in grids[0][1]] == ["Até 1.042,48", "144,21", "72,11", "216,32"]
    assert grids[1][-2][0] == dict(column=1, columns=1, rows=2, text="d) embargos")
    assert grids[1][-1][0]["column"] == 2
    assert "8. As custas previstas" in pages[-1]["blocks"][-1]["text"]
    changed = dict(publisher_record={**row, "texto_integral": URL + ".old"})
    apply_fee_facsimile(changed)
    assert "commencement_date" not in changed and "facsimile" not in changed


def test_tax_amendment_has_known_effects_and_undated_publication():
    from overlay.ingest.parsers.sapl.am_fees import apply_tax_code_facsimile
    url = "http://sapl.al.am.leg.br/media/sapl/public/normajuridica/2004/828/828_texto_integral.pdf"
    row = dict(id=828, tipo=2, numero="37", ano=2004, data="2004-09-28", texto_integral=url)
    doc = dict(publisher_record=row, availability="metadata_only")
    apply_tax_code_facsimile(doc)
    assert doc["effects_from"] == "2005-01-01" and "commencement_date" not in doc
    assert doc["commencement_evidence"]["page"] == doc["facsimile"]["pages"] == 13
    assert "alínea “c”" in doc["commencement_evidence"]["text"]
    assert doc["availability"] == "full_text"
    first, second = doc["articles"]
    assert [first["number"], second["number"]] == ["1", "2"]
    assert "Art.178" in first["text"] and "TAXA DE SAÚDE PÚBLICA" in first["text"]
    assert "C 01 1ª via de CNH 27,61" in " ".join(first["text"].split())
    assert second["text"].endswith("de 2005.")
