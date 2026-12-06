import gzip
from hashlib import sha256
import json
from pathlib import Path
import unittest

from overlay.ingest.parsers.sapl.inventory import inspect, parse_page


ROOT = Path(__file__).resolve().parents[5]


class ObservedTests(unittest.TestCase):
    def test_archived_pages_and_law_trace(self):
        registry = json.loads((ROOT / "overlay/manifests/state-sources.json").read_bytes())
        for uf, expected in (("ac", 3736), ("ro", 12506)):
            with self.subTest(uf=uf):
                survey = next(row for row in registry if row["uf"] == uf.upper())
                report_path = ROOT / survey["count_source"]
                probe_path = report_path.with_name("probe.json.gz").relative_to(ROOT)
                probe, = (p for p in survey["probe"] if p.get("path") == str(probe_path))
                raw = gzip.decompress((ROOT / probe["path"]).read_bytes())
                self.assertEqual(sha256(raw).hexdigest(), probe["sha256"])
                total, _, _, _, rows = parse_page(raw, 1)
                self.assertEqual((total, len(rows)), (expected, 10))
                report, records = inspect(uf, report_path.parent)
                self.assertEqual(report, json.loads(report_path.read_bytes()))
                self.assertEqual(sum(report["by_year"].values()), len(records))
                self.assertEqual(sum(report["by_tipo"].values()), len(records))
                self.assertEqual(sum(sum(c.values()) for c in report["by_year_tipo"].values()), len(records))
                self.assertEqual(report["total_entries"], survey["count"])
                self.assertEqual(report["publication"], "pending")
                self.assertEqual(survey["publication"], "verified" if uf == "ro" else "pending")
                if uf == "ro":
                    page = survey["sapl_page"]
                    raw = (ROOT / page["path"]).read_bytes()
                    self.assertEqual(sha256(raw).hexdigest(), page["sha256"])
                    _, _, _, _, cached = parse_page(raw, 24)
                    records = {row["id"]: row for row in cached}
                if survey["sample"]:
                    sample = survey["sample"]
                    self.assertEqual(records[sample["id"]]["texto_integral"], sample["original_text_url"])
                    self.assertEqual(sha256((ROOT / sample["path"]).read_bytes()).hexdigest(), sample["sha256"])
