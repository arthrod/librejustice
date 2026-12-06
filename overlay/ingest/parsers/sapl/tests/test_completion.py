from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from overlay.ingest.parsers.sapl.inventory import inspect, page_url
from overlay.ingest.parsers.sapl.transport import acquire


class CompletionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.raw = json.dumps({
            "pagination": dict(page=1, total_entries=1, total_pages=1, start_index=1, end_index=1),
            "results": [dict(id=1, tipo=1, ano=2020, numero="14", __str__="Lei nº 14")],
        }).encode()
        self.hashes = {"1": sha256(self.raw).hexdigest()}

    def test_manifest_requires_its_own_page_digests(self):
        (self.root / "1.json").write_bytes(self.raw)
        (self.root / "report.json").write_text(json.dumps({"sha256": self.hashes}))
        for uf in ("am", "al"):
            with self.subTest(uf=uf):
                manifest = dict(uf=uf, first_url=page_url(uf, 1), pages=1, count=1)
                path = self.root / "manifest.json"
                path.write_text(json.dumps(manifest))
                self.assertEqual(inspect(uf, self.root)[0]["status"], "partial")
                path.write_text(json.dumps(dict(manifest, sha256=self.hashes)))
                self.assertEqual(inspect(uf, self.root)[0]["status"], "complete")

    @patch("overlay.ingest.parsers.sapl.transport.Client.read")
    def test_failed_revalidation_revokes_completion_until_success(self, read):
        read.return_value = self.raw
        acquire("am", self.root)
        receipt = self.root / "receipts/1.json"
        original = receipt.read_bytes()
        receipt.write_text("{}")
        with self.assertRaisesRegex(ValueError, "invalid receipt"):
            acquire("am", self.root)
        self.assertEqual(inspect("am", self.root)[0]["status"], "partial")
        receipt.write_bytes(original)
        acquire("am", self.root)
        self.assertEqual(inspect("am", self.root)[0]["status"], "complete")
        read.assert_called_once()
