"""Offline checks against publisher bytes and the independent UF roster."""
from datetime import date, datetime, timezone
import gzip
import hashlib
import json
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

from overlay.config.generate_reader_sources import render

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
                dates = [p.get("observed_at") or p.get("at") for p in row["probe"] or []]
                # A date-only receipt has day precision. Prefer a timed receipt on that day.
                dated = [datetime.fromisoformat(d) for d in dates if d]
                instants = [d if d.tzinfo else d.replace(tzinfo=timezone.utc) for d in dated]
                if instants:
                    self.assertEqual(instants[-1], max(instants))
                if row["status"] == "blocked":
                    self.assertTrue(row["probe"])
                if row["sample"]:
                    sample = row["sample"]
                    data = (ROOT / sample["path"]).read_bytes()
                    if sample["path"].endswith(".gz"):
                        data = gzip.decompress(data)
                    self.assertEqual(hashlib.sha256(data).hexdigest(), sample["sha256"])

    def test_reader_labels_cover_registry(self):
        table = (ROOT / "overlay/config/reader-sources.tsv").read_text()
        self.assertEqual(table, render())
        entries = [line.split("\t") for line in table.splitlines() if not line.startswith("#")]
        states = {source: (name, label) for source, name, label in entries if name}
        self.assertCountEqual(states, [uf.lower() + "_estadual" for uf in UFS.split()])
        self.assertEqual(len(entries), len(states) + 3)
        for row in self.rows:
            uf = row["uf"]
            name, label = states[uf.lower() + "_estadual"]
            with self.subTest(uf=uf):
                self.assertTrue(name)
                self.assertTrue(row["publisher"].endswith(name))
                expected = ("Assembleia Legislativa do Estado de São Paulo"
                            if uf == "SP" else row["publisher"])
                self.assertEqual(label, expected)
        self.assertEqual(states["df_estadual"][0], "Distrito Federal")
        self.assertEqual(states["ms_estadual"][0], "Mato Grosso do Sul")
        self.assertEqual(
            {source: label for source, name, label in entries if not name},
            {"sp_municipal": "Prefeitura de São Paulo", "federal": "Legislação federal",
             "cvm": "Comissão de Valores Mobiliários"},
        )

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

    def test_independent_source_receipts(self):
        class CatalogueLinks(HTMLParser):
            def __init__(self, base_url):
                super().__init__()
                self.base_url = base_url
                self.urls = set()

            def handle_starttag(self, tag, attrs):
                href = dict(attrs).get("href")
                if tag == "a" and href:
                    self.urls.add(urljoin(self.base_url, href))

        for row in self.rows:
            if row["uf"] not in {"ES", "MT", "RR", "TO"}:
                continue
            with self.subTest(uf=row["uf"]):
                self.assertIn("reference", row)
                for item in (row["sample"], row["reference"]):
                    data = (ROOT / item["path"]).read_bytes()
                    if item["path"].endswith(".gz"):
                        data = gzip.decompress(data)
                    self.assertEqual(hashlib.sha256(data).hexdigest(), item["sha256"])
                    self.assertTrue(any(
                        p["url"] == item["url"] and p["http_status"] == 200
                        and p["bytes"] == len(data) and p["observed_at"] == item["fetched_at"]
                        for p in row["probe"]
                    ))
                    if item == row["reference"]:
                        links = CatalogueLinks(item["url"])
                        links.feed(data.decode("utf-8"))
                        self.assertIn(row["sample"]["url"], links.urls)
                        if "gazette" in row:
                            self.assertIn(row["gazette"]["url"], links.urls)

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

    def test_mg_partial_inventory_matches_the_official_tax_law_listing(self):
        mg = next(r for r in self.rows if r["uf"] == "MG")
        self.assertIsNone(mg["count"])
        self.assertIn("partial_inventory", mg)
        partial = mg["partial_inventory"]
        capture = gzip.decompress((ROOT / partial["path"]).read_bytes())
        self.assertEqual(hashlib.sha256(capture).hexdigest(), partial["sha256"])
        from html.parser import HTMLParser

        class Links(HTMLParser):
            def handle_starttag(self, tag, attrs):
                if tag == "a":
                    url = dict(attrs).get("href", "")
                    if "/leis/2024/l" in url:
                        links.add(url)

        links = set()
        Links().feed(capture.decode("cp1252"))
        self.assertEqual(len(links), 9)
        self.assertEqual(sorted(links), partial["act_paths"])
        self.assertIn("/empresas/legislacao_tributaria/leis/2024/l25087_2024.html", links)

    def test_survey_evidence(self):
        for row in self.rows:
            if "legislation_publisher" not in row:
                continue
            with self.subTest(uf=row["uf"]):
                self.assertTrue(row["enumeration"])
                self.assertTrue(row["scope"])
                if row["sample"]:
                    sample = row["sample"]
                    self.assertLessEqual(date.fromisoformat(sample["law_date"]),
                                         datetime.fromisoformat(sample["fetched_at"].replace("Z", "+00:00")).date())
                    self.assertTrue(sample["url"].startswith("https://"))
                else:
                    obstacle = row["access_obstacle"]
                    response = (ROOT / obstacle["response_path"]).read_bytes()
                    self.assertEqual(hashlib.sha256(response).hexdigest(), obstacle["sha256"])

    def test_survey_fixture_matches_publisher_observations(self):
        observations = list((ROOT / "overlay/fixtures/raw").glob("*/e1-survey.json"))
        expected = [ROOT / row["survey_fixture"] for row in self.rows if row.get("survey_fixture")]
        self.assertTrue(expected)
        self.assertCountEqual(observations, expected)
        for path in observations:
            evidence = json.loads(path.read_text())
            with self.subTest(uf=evidence["uf"]):
                row = next(r for r in self.rows if r["uf"] == evidence["uf"])
                self.assertEqual(row["survey_fixture"], str(path.relative_to(ROOT)))
                for probe in evidence["requests"]:
                    self.assertTrue(datetime.fromisoformat(probe["at"]).tzinfo)
                latest = max(evidence["requests"], key=lambda request: datetime.fromisoformat(request["at"]))
                self.assertTrue(any(
                    probe["url"] == latest["url"] and probe.get("observed_at") == latest["at"]
                    for probe in row["probe"] or []
                ), "latest survey observation missing from registry")
                if row["sample"]:
                    sample = row["sample"]
                    capture = ROOT / sample["path"]
                    self.assertEqual(capture.parent, path.parent)
                    self.assertEqual(list(path.parent.glob("*" + capture.suffix)), [capture])
                    law_date = date.fromisoformat(sample["law_date"])
                    if sample["published_on"]:
                        date.fromisoformat(sample["published_on"])
                    self.assertLessEqual(law_date, datetime.fromisoformat(sample["fetched_at"]).date())
                    if row["text_format"] == "application/pdf":
                        data = capture.read_bytes()
                        self.assertTrue(data.startswith(b"%PDF-"))
                        self.assertIn(b"%%EOF", data[-1024:])
                    self.assertTrue(any(p["url"] == sample["url"]
                                        and p["at"] == sample["fetched_at"]
                                        and p["http_status"] == 200
                                        and p["bytes"] == capture.stat().st_size
                                        for p in evidence["requests"]))
