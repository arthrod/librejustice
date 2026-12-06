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
