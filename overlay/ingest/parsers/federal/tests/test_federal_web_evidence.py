import json
from unittest import TestCase

from overlay.ingest.parsers.federal import legin_crosscheck


class FederalWebEvidenceTests(TestCase):
    def test_public_crosscheck_replays_official_captures(self):
        frozen = legin_crosscheck.DATA / "camara/crosscheck.json"
        self.assertTrue(frozen.exists(), "the sources page needs a replayable Câmara cross-check")
        rows = json.loads(frozen.read_bytes())
        expected = {}
        for year, row in legin_crosscheck.report().items():
            pair = row["comparison"]
            expected[year] = {
                "camara": len(row["camara_ids"]),
                "matched": pair["matched"] if pair else None,
                "union": pair["denominator"] if pair else None,
            }
        self.assertEqual(rows, expected)
