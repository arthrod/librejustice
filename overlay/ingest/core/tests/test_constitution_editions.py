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
