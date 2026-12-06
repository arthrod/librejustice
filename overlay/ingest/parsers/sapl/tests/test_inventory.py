import json
import tempfile
import unittest
from pathlib import Path

from overlay.ingest.parsers.sapl.inventory import inspect, diff, page_url


class InventoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pages = {}
        for n in (1, 2):
            self.pages[n] = dict(pagination=dict(page=n, total_entries=2, total_pages=2,
                                                 start_index=n, end_index=n),
                                 results=[dict(id=n, tipo=4, ano=2000, __str__=f"Lei Ordinária nº {n}, de 2000")])
        self.manifest = dict(uf="ac", pages=2, count=2, first_url=page_url("ac", 1))

    def report(self):
        for n, doc in self.pages.items():
            (self.root / f"{n}.json").write_text(json.dumps(doc))
        (self.root / "manifest.json").write_text(json.dumps(self.manifest))
        return inspect("ac", self.root)

    def test_complete_and_diff(self):
        report, rows = self.report()
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["by_year_tipo"], {"2000": {"4": 2}})
        self.assertEqual(diff(rows, rows), {"added": [], "removed": [], "changed": []})
        self.pages[2]["results"][0]["ano"] = 2001
        self.assertEqual(diff(rows, self.report()[1])["changed"], [2])

    def test_duplicate(self):
        self.pages[2]["results"][0]["id"] = 1
        self.assertEqual(self.report()[0]["status"], "partial")

    def test_counts_and_positions(self):
        for key in ("page", "total_entries", "total_pages", "start_index", "end_index"):
            with self.subTest(key=key):
                pg = self.pages[2]["pagination"]
                old = pg[key]
                pg[key] = 3
                self.assertEqual(self.report()[0]["status"], "partial")
                pg[key] = old

    def test_incomplete(self):
        del self.pages[1]
        self.assertEqual(self.report()[0]["missing_pages"], [1])

    def test_archive_detects_changed_row_bytes(self):
        import gzip
        report, rows = self.report()
        archive = self.root / "archive"
        inspect("ac", self.root, freeze=archive)
        self.assertEqual(inspect("ac", archive), (report, rows))
        self.pages[1]["results"][0]["tipo"] = 3
        (archive / "1.json.gz").write_bytes(gzip.compress(json.dumps(self.pages[1]).encode()))
        bad, _ = inspect("ac", archive)
        self.assertEqual(bad["status"], "partial")
        self.assertIn("page 1: capture hash mismatch", bad["errors"])

    def test_manifest_origin(self):
        self.manifest["uf"] = "ro"
        self.assertEqual(self.report()[0]["status"], "partial")

    def test_identity_fields_are_required(self):
        for field in ("id", "ano", "tipo"):
            row = self.pages[2]["results"][0]
            original = row.pop(field)
            self.assertEqual(self.report()[0]["status"], "partial")
            row[field] = original
