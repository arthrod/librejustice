from collections import Counter
from unittest import TestCase
from zipfile import ZipFile

from overlay.ingest.parsers.federal import camara_scanner as scanner


class CamaraScannerTests(TestCase):
    def test_frozen_matches(self):
        rows = scanner.matched_rows()
        self.assertEqual(Counter(row["year"] for row in rows), {
            1891: 8, 1920: 4, 1946: 12, 1970: 5, 1990: 2,
            2005: 3, 2015: 5, 2020: 5, 2025: 13,
        })
        for key in ("identity", "detail_url", "camara_id", "senate_id"):
            self.assertEqual(len({row[key] for row in rows}), 57)
        row = next(r for r in rows if r["number"] == "14-A")
        self.assertEqual(row["identity"], "LEI-n:1891-10-16:14-A")
        self.assertEqual(row["senate_id"], "540830")

    def test_misbound_title_link_and_duplicate_rows_fail(self):
        with ZipFile(scanner.DATA / "camara/yearly-search.zip") as archive:
            page = archive.read("1920.html").decode()
        for bad in (page.replace("lei-4050-", "lei-4051-"),
                    page.replace("571018-norma", "570293-norma")):
            with self.assertRaises(ValueError):
                scanner.detail_links(bad, 1920, "LEI-n")
