"""Verify F3 using actual linked publisher bytes and the independent F1/F2 freezes."""

from collections import Counter
from datetime import date
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest import TestCase
from urllib.parse import urljoin, urlsplit
from zipfile import ZipFile

from overlay.ingest.parsers.federal import camara_acquisition
from overlay.ingest.parsers.federal.legin_crosscheck import DATA


class Links(HTMLParser):
    def __init__(self, raw, url):
        super().__init__()
        self.url = url
        self.links = set()
        # URL paths in frozen LegIn anchors are ASCII on both UTF-8 and Latin-1 pages.
        self.feed(raw.decode("latin-1"))
        self.close()

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href")
        if tag == "a" and href:
            self.links.add(urljoin(self.url, href))


class CamaraFreezeTests(TestCase):
    def test_replay_attribution_and_coverage(self):
        capture = DATA / "camara/publication-captures.zip"
        expected = json.loads((DATA / "camara/publication-summary.json").read_bytes())
        with TemporaryDirectory() as temp:
            output = Path(temp)
            actual = camara_acquisition.run(capture, output)
            self.assertEqual(expected, actual)
            ledger = (output / "acts.jsonl").read_bytes()
        self.assertEqual(sha256(ledger).hexdigest(), expected["ledger_sha256"])
        rows = [json.loads(line) for line in ledger.splitlines()]
        self.assertEqual(len(rows), 57)
        self.assertEqual(len({row["senate_id"] for row in rows}), 57)

        missing = {"original": [], "compiled": []}
        buckets = Counter()
        years = Counter()
        with ZipFile(DATA / "senate/annual-lists.zip") as senate:
            frozen_senate = {}
            for year in {row["year"] for row in rows}:
                raw = json.loads(senate.read(f"{year}.json"))
                for entry in raw["ListaDocumento"]["documentos"]["documento"]:
                    frozen_senate[entry["id"]] = entry
        with ZipFile(capture) as archive, ZipFile(DATA / "camara/yearly-search.zip") as searches:
            receipts = json.loads(archive.read("receipts.json"))
            self.assertEqual({urlsplit(url).netloc for url in receipts}, {"www2.camara.leg.br"})
            for url, receipt in receipts.items():
                raw = archive.read(receipt["sha256"])
                self.assertEqual(len(raw), receipt["bytes"], url)
                self.assertEqual(sha256(raw).hexdigest(), receipt["sha256"], url)
            for row in rows:
                uid = row["senate_id"]
                entry = frozen_senate[uid]
                self.assertEqual(entry["tipo"], row["type"])
                self.assertEqual(entry["dataassinatura"], date.fromisoformat(row["date"]).strftime("%d/%m/%Y"))
                number = entry["numero"] + (f"-{entry['complemento']}" if entry.get("complemento") else "")
                self.assertEqual(number, row["number"])
                detail = row["detail_url"]
                prefix = detail.removesuffix("norma-pl.html")
                self.assertIn(detail.encode("ascii"), searches.read(f"{row['year']}.html"))
                catalog = archive.read(receipts[detail]["sha256"])
                linked = set()
                pending = list(Links(catalog, detail).links)
                while pending:
                    url = pending.pop()
                    if url in linked or not url.startswith(prefix) or not re.fullmatch(
                        r"(publicacaooriginal-[0-9]+-pl|normaatualizada-pl)\.html", url[len(prefix):]
                    ):
                        continue
                    linked.add(url)
                    self.assertIn(url, receipts, f"missing capture of publisher link for {uid}")
                    pub_raw = archive.read(receipts[url]["sha256"])
                    pending.extend(Links(pub_raw, url).links)
                seen_roles = set()
                editions = row["versions"] + row["incomplete"]
                for doc in editions:
                    url = doc["source_url"]
                    raw = archive.read(receipts[url]["sha256"])
                    self.assertTrue(url.startswith(prefix), url)
                    self.assertEqual(doc["capture"]["sha256"], sha256(raw).hexdigest())
                    self.assertEqual(receipts[url]["bytes"], len(raw))
                    self.assertEqual((doc["number"].upper(), doc["date"]), (row["number"], row["date"]))
                    if doc["role"] == "compiled":
                        self.assertEqual(url, prefix + "normaatualizada-pl.html")
                        self.assertTrue(doc["consolidated"])
                    else:
                        self.assertEqual(doc["role"], "original")
                        self.assertRegex(url[len(prefix):], r"^publicacaooriginal-[0-9]+-pl\.html$")
                    if doc["availability"] == "full_text":
                        self.assertIn(doc, row["versions"])
                        self.assertFalse(doc.get("publication_gaps"))
                        self.assertIn(doc["articles"][0]["number"], {"1", "único"})
                        article_numbers = [article["number"] for article in doc["articles"]]
                        if row["identity"] == "LEI-n:1946-10-04:1":
                            self.assertEqual(article_numbers, ["único"])
                            self.assertIn("combate às nuvens de gafanhotos", doc["articles"][0]["text"])
                        if row["identity"] == "LCP:1990-01-11:63":
                            self.assertTrue({"2", "3"} <= set(article_numbers))
                        if row["identity"] == "LCP:2015-06-01:150":
                            self.assertTrue({"31", "42"} <= set(article_numbers))
                        if row["identity"] == "LCP:2025-01-15:213":
                            self.assertFalse({"108", "118"} & set(article_numbers))
                        seen_roles.add(doc["role"])
                    else:
                        self.assertIn(doc, row["incomplete"])
                        self.assertTrue(doc["publication_gaps"])
                if row["identity"] == "LEI-n:1920-01-13:4050":
                    # Arts. 7 and 8 require personnel schedules A–D and budget E.
                    # The original ends after Art. 13 and the signatures.
                    self.assertNotIn("original", seen_roles)
                if row["identity"] == "LEI-n:1946-12-02:3":
                    # The one-line totals by ministry in Article 3 summarize the
                    # appropriations. Annexes 1 through 22 are missing.
                    self.assertNotIn("original", seen_roles)
                for doc in editions:
                    self.assertIn(doc["source_url"], linked)
                for role in missing:
                    if role not in seen_roles:
                        missing[role].append(uid)
                bucket = "full_text" if seen_roles else (
                    "failed" if row["errors"] and not row["incomplete"] else "metadata_only")
                self.assertEqual(row["bucket"], bucket)
                buckets[bucket] += 1
                years[str(row["year"]), bucket] += 1
        self.assertEqual({k: sorted(v) for k, v in missing.items()}, expected["missing_complete_version"])
        self.assertEqual(buckets, Counter(expected["acquisition"]["A"]))
        for year, counts in expected["matched_years"].items():
            for bucket, count in counts["acquisition"]["A"].items():
                self.assertEqual(years[year, bucket], count)
        baseline = json.loads((DATA / "senate/acquisition-summary.json").read_bytes())
        self.assertEqual(expected["all_frozen"]["before"], baseline["tiers"])
        self.assertEqual(expected["frozen_acts"], baseline["acts"])
        self.assertEqual(expected["baseline_ledger_sha256"], baseline["ledger_sha256"])
        with ZipFile(DATA / "senate/acquisition-captures.zip") as f1:
            prior_ids = {m[1] for name in f1.namelist()
                         if (m := re.fullmatch(r"senado_pub_([0-9]+)_[0-9]+\.html", name))}
        self.assertEqual(len(prior_ids), baseline["tiers"]["A"]["full_text"])
        self.assertTrue(prior_ids.isdisjoint(row["senate_id"] for row in rows))
        total_after = Counter(baseline["tiers"]["A"])
        total_after["metadata_only"] -= len(rows)
        total_after.update(buckets)
        self.assertEqual(total_after, Counter(expected["all_frozen"]["after"]["A"]))
        self.assertEqual(expected["matched"]["full_text_gain"]["A"], buckets["full_text"])
        for tier in ("B", "C"):
            self.assertEqual(expected["all_frozen"]["after"][tier], baseline["tiers"][tier])
