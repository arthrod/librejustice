import json
import tempfile
import unittest
from pathlib import Path

from overlay.ingest.constitutions import coverage, replay, INVENTORY


class ConstitutionEditionTest(unittest.TestCase):
    def test_dated_consolidation_does_not_prove_current_status(self):
        row = replay(INVENTORY / "CE/receipt.json")
        self.assertEqual(row["status"], "unknown")
        self.assertIn("136/2026", row["edition"])
        self.assertIn("Art. 336.", row["text"])

    def test_inventory_accounts_for_every_unit_once(self):
        rows = coverage()
        self.assertEqual(len({row["uf"] for row in rows}), 27)
        self.assertEqual(len(rows), 27)

    def test_changed_bytes_fail_before_ingestion(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "CE"
            folder.mkdir()
            receipt = json.loads((INVENTORY / "CE/receipt.json").read_text())
            (folder / receipt["artifact"]).write_bytes(b"replacement")
            path = folder / "receipt.json"
            path.write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, "digest"):
                replay(path)

    def test_bahia_retains_both_wordings_and_neither_proves_current_status(self):
        historic = replay(INVENTORY / "BA/ec12/receipt.json")
        later = replay(INVENTORY / "BA/receipt.json")
        self.assertIn("tomarão posse em 1º de janeiro", " ".join(historic["text"].split()))
        self.assertIn("tomarão posse no dia 6 de janeiro", " ".join(later["text"].split()))
        self.assertEqual((historic["status"], later["status"]), ("unknown", "unknown"))

    def test_alesp_revocation_is_edition_specific(self):
        historic = replay(INVENTORY / "SP/1967/receipt.json")
        later = replay(INVENTORY / "SP/receipt.json")
        self.assertEqual((historic["status"], later["status"]), ("revoked", "unknown"))
        self.assertIsNone(later["amendment_cutoff"])

    def test_alesp_checks_original_digest_and_revocation_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "SP"
            folder.mkdir()
            path = folder / "receipt.json"
            original = json.loads((INVENTORY / "SP/receipt.json").read_text())
            name = original["artifact"]
            (folder / name).write_bytes((INVENTORY / "SP" / name).read_bytes())
            for overrides in ({"source_sha256": "0" * 64}, {"legal_status": "revoked"}):
                with self.subTest(overrides=overrides):
                    path.write_text(json.dumps({**original, **overrides}))
                    with self.assertRaises(ValueError):
                        replay(path)

    def test_federal_district_is_an_organic_law(self):
        record = replay(INVENTORY / "DF/receipt.json")
        self.assertEqual(record["doc_type"], "lei_organica")
        self.assertEqual(record["observed_amendment_date"], "2026-11-11")
        self.assertIsNone(record["amendment_cutoff"])

    def test_article_boundaries_preserve_the_end_of_each_bahia_edition(self):
        from overlay.ingest.constitution_articles import edition_articles

        for directory in ("BA", "BA/ec12"):
            with self.subTest(directory=directory):
                record = replay(INVENTORY / directory / "receipt.json")
                articles = edition_articles(record)
                last = articles[-1]
                self.assertEqual((last["section"], last["number"]), ("transitional", "66"))
                self.assertIn("Estado.", last["text"])
                self.assertNotIn("Salvador", last["text"])
                self.assertEqual(edition_articles({**record, "retained_scope": "selected_pages"}), [])

    def test_historical_wording_stays_under_its_own_number(self):
        from overlay.ingest.constitution_articles import edition_articles

        articles = edition_articles(replay(INVENTORY / "MG/receipt.json"))
        by_number = {row["number"]: row["text"] for row in articles if row["section"] == "transitional"}
        for number in ("25", "26", "27"):
            self.assertIn("Artigos 25, 26 e 27 - Declarada a inconstitucionalidade", by_number[number])
            self.assertIn("Redação anterior:", by_number[number])
        self.assertIn("Ficam restabelecidos os cargos", by_number["26"])
        self.assertNotIn("Ficam restabelecidos os cargos", by_number["27"])

    def test_organizational_headings_do_not_bleed_into_previous_article(self):
        from overlay.ingest.constitution_articles import edition_articles

        for uf, number, ending in (("BA", "3", "reconhecido por lei."), ("DF", "5", "III - iniciativa popular.")):
            with self.subTest(uf=uf):
                record = replay(INVENTORY / uf / "receipt.json")
                article = next(row for row in edition_articles(record) if row["number"] == number)
                self.assertNotIn("TÍTULO II", article["text"])
                self.assertTrue(article["text"].endswith(ending))
                self.assertIn("TÍTULO II", record["text"])
