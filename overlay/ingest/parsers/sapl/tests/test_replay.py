import gzip
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from overlay.ingest.parsers.sapl import inventory
from overlay.ingest.parsers.sapl.replay import replay_inventory


class ReplayTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def page(self, n, uf="ac"):
        raw = json.dumps(dict(
            pagination=dict(page=n, total_entries=2, total_pages=2, start_index=n, end_index=n,
                            links=dict(next=inventory.page_url(uf, 2) if n == 1 else None,
                                       previous=inventory.page_url(uf, 1) if n == 2 else None)),
            results=[dict(id=10 + n, ano=2020, tipo=1, __str__=f"Lei Ordinária nº {n}, de 2020")],
        )).encode()
        (self.root / f"{n}.json").write_bytes(raw)
        return raw

    def replay(self):
        return replay_inventory("ac", self.root)

    def test_partial_sequence_manifest_and_frozen_bytes(self):
        raw = self.page(2)
        report, rows = self.replay()
        self.assertEqual(report["missing_pages"], [1])
        self.assertFalse(report["page_sequence_complete"])
        self.assertEqual(report["captured_pages"], 1)
        row, = rows
        self.assertEqual((row.page, row.row["id"], row.page_url, row.page_sha256),
                         (2, 12, inventory.page_url("ac", 2), sha256(raw).hexdigest()))
        self.page(1)
        report, _ = self.replay()
        self.assertTrue(report["page_sequence_complete"])
        self.assertEqual(report["status"], "partial")
        inventory.save(self.root / "manifest.json", dict(uf="ac", count=2, pages=2,
                       first_url=inventory.page_url("ac", 1)))
        frozen = self.root / "frozen"
        inventory.inspect("ac", self.root, freeze=frozen)
        self.root = frozen
        report, rows = self.replay()
        self.assertEqual(report["status"], "complete")
        self.assertEqual([r.page for r in rows], [1, 2])
        (frozen / "2.json.gz").write_bytes(gzip.compress(raw + b" "))
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.replay()

    def test_rejects_wrong_publisher(self):
        self.page(1, uf="ro")
        with self.assertRaisesRegex(ValueError, "pagination link"):
            self.replay()

    def test_unbound_partial_page_needs_publisher_origin(self):
        raw = json.loads(self.page(1, uf="ro"))
        del raw["pagination"]["links"]
        (self.root / "1.json").write_text(json.dumps(raw))
        with self.assertRaisesRegex(ValueError, "publisher origin"):
            self.replay()
