from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile
import tempfile
import unittest

from overlay.ci.q1_baseline import load


OVERLAY = Path(__file__).resolve().parents[2]


class HistoricalBaselineTests(unittest.TestCase):
    def test_state_replay_keeps_verified_text_and_historical_metadata_apart(self):
        rj_report = json.loads((OVERLAY / "inventories/rj_estadual/coverage.json").read_bytes())
        cases = [
            ("ac", "inventories/sapl/ac", "urn:jl:ac_estadual:sapl:2508", 3735, 1),
            ("pr", "fixtures/raw/pr_estadual", "pr_estadual:331114", 17723, 1),
            ("rj", "inventories/rj_estadual/ordinary-index", None, 225, rj_report["buckets"]["full_text"]),
        ]
        for source, relative, key, expected, full in cases:
            with self.subTest(source=source):
                docs = load(source, OVERLAY / relative)
                self.assertEqual(len(docs), expected)
                self.assertEqual(sum(d["availability"] == "full_text" for d in docs.values()), full)
                if key is not None:
                    self.assertTrue(docs[key]["text"].strip())
                    self.assertTrue(docs[key]["date"])
                if source == "rj":
                    self.assertNotIn("rj_estadual:b9743798cdbd663203258b2b00639e8e", docs)
                self.assertTrue(all(not d["text"] for d in docs.values() if d["availability"] == "metadata_only"))

    def test_federal_annual_replay_retains_captured_publications(self):
        docs = load("federal", OVERLAY / "inventories/federal/senate")
        self.assertEqual(len(docs), 15076)
        self.assertEqual(sum(bool(d["text"]) for d in docs.values()), 3)
        original = docs["federal_senate:549954"]
        self.assertEqual(original["date"], "1990-09-11")
        self.assertEqual(original["capture"]["role"], "original_text")

    def test_refrozen_senate_year_keeps_only_matching_historical_identities(self):
        root = OVERLAY / "inventories/federal/senate"
        summary = json.loads((root / "summary.json").read_bytes())
        receipt = summary["years"]["1990"]
        with ZipFile(root / "annual-lists.zip") as bundle:
            body = json.loads(bundle.read("1990.json"))
        for row in body["ListaDocumento"]["documentos"]["documento"]:
            if row["id"] == "549954":
                row["numero"] = "123456"
        raw = json.dumps(body).encode()
        receipt["sha256"] = sha256(raw).hexdigest()
        summary.update(years={"1990": receipt}, raw_rows=receipt["raw_rows"], distinct_acts=receipt["count"])
        with tempfile.TemporaryDirectory() as directory:
            altered = Path(directory)
            (altered / "summary.json").write_text(json.dumps(summary))
            with ZipFile(altered / "annual-lists.zip", "w") as bundle:
                bundle.writestr("1990.json", raw)
            docs = load("federal", altered)
            self.assertEqual(len(docs), receipt["count"])
            self.assertEqual(docs["federal_senate:549954"]["availability"], "metadata_only")
            self.assertEqual(docs["federal_senate:549945"]["availability"], "full_text")

    def test_federal_refuses_an_unpinned_pilot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "federal.jsonl"
            path.write_text('{}\n')
            with self.assertRaisesRegex(ValueError, "pilot.*digest"):
                load("federal", OVERLAY / "inventories/federal/senate", path)

    def test_state_baseline_refuses_an_unrelated_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises((ValueError, FileNotFoundError)):
                load("rj", Path(directory))
