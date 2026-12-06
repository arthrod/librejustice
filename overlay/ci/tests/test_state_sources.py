"""Offline checks against publisher bytes and the independent UF roster."""
from datetime import date, datetime
import gzip
import hashlib
import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = ROOT / "overlay/manifests/state-sources.json"
UFS = "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO"


class StateSources(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(REGISTRY.read_text())

    def test_roster_and_evidence(self):
        self.assertCountEqual([r["uf"] for r in self.rows], UFS.split())
        for row in self.rows:
            with self.subTest(uf=row["uf"]):
                self.assertTrue(row["publisher"] and row["legislature_host"])
                self.assertIn(row["status"], {"unverified", "blocked", "sampled"})
                self.assertEqual(row["status"] == "sampled", bool(row["sample"]))
                self.assertEqual(row["count"] is None, row["count_source"] is None)
                if row["status"] == "blocked":
                    self.assertTrue(row["probe"])
                if row["sample"]:
                    sample = row["sample"]
                    data = (ROOT / sample["path"]).read_bytes()
                    self.assertEqual(hashlib.sha256(data).hexdigest(), sample["sha256"])

    def test_requested_survey_evidence(self):
        rows = {r["uf"]: r for r in self.rows}
        for folder in (ROOT / "overlay/fixtures/raw").glob("*_estadual_e1"):
            uf = folder.name.split("_")[0].upper()
            row = rows[uf]
            with self.subTest(uf=uf):
                self.assertTrue(row["enumeration"])
                self.assertTrue(row["inventory_scope"])
                if row["status"] == "blocked":
                    observations = json.loads((ROOT / row["probe_fixture"]).read_text())
                    self.assertEqual(observations, row["probe"])
                    self.assertFalse(row["sample"])
                    continue
                sample = row["sample"]
                path = ROOT / sample["path"]
                self.assertEqual(path.parent, folder)
                capture = next(p for p in row["probe"] if p["url"] == sample["url"])
                self.assertEqual(capture["http_status"], 200)
                self.assertEqual(capture["bytes"], path.stat().st_size)
                self.assertEqual(capture["observed_at"], sample["fetched_at"])
                self.assertLessEqual(date.fromisoformat(sample["law_date"]),
                                     datetime.fromisoformat(sample["fetched_at"]).date())
                if row["text_format"] == "application/pdf":
                    data = path.read_bytes()
                    self.assertTrue(data.startswith(b"%PDF-"))
                    self.assertTrue(data.rstrip().endswith(b"%%EOF"))

    def test_sp_inventory_and_original_law(self):
        sp = next(r for r in self.rows if r["uf"] == "SP")
        summary = json.loads((ROOT / sp["count_source"]).read_text())
        xml = gzip.decompress((ROOT / sp["inventory_fixture"]).read_bytes())
        self.assertEqual(hashlib.sha256(xml).hexdigest(), summary["sha256"])
        self.assertEqual(xml.count(b"<norma>"), sp["count"])
        self.assertEqual(summary["source_url"], sp["enumeration"])
        excerpt = ET.parse(ROOT / "overlay/fixtures/raw/sp_estadual/alesp_normas_excerpt.xml")
        law = excerpt.find("./norma[idNorma='8716']")
        self.assertEqual((law.findtext("numero"), law.findtext("data")), ("863", "1999-12-29"))
        self.assertIn(b"<idNorma>8716</idNorma>", xml)
        sample = sp["sample"]
        self.assertEqual(sample["record_url"], law.findtext("urlFicha"))
        self.assertEqual(sample["sha256"], "c3921b4f0ca53ce003d3100744100868ad9babf0232a88433ac710fd39a12de0")
        self.assertIn(b"Artigo 1&#176;", (ROOT / sample["path"]).read_bytes())
