from unittest import TestCase

from overlay.ingest.parsers.federal import legin_crosscheck as audit


class CrosscheckTests(TestCase):
    def test_exact_threshold_and_offsetting_ids(self):
        baseline = set(range(100))
        self.assertFalse(audit.compare(baseline, baseline - {1})["above_one_percent"])
        result = audit.compare(baseline, baseline - {1} | {100})
        self.assertEqual(result["denominator"], 101)
        self.assertEqual(result["senate_only"], [1])
        self.assertEqual(result["camara_only"], [100])
        self.assertTrue(result["above_one_percent"])

    def test_partial_page_rejected(self):
        with self.assertRaises(ValueError):
            audit.camara_ids("Exibindo resultados de 1 a 15 de 19", 1990, "LCP")

    def test_replay(self):
        rows = audit.report()
        self.assertEqual(len(rows), 10)
        self.assertIsNone(rows["1988"]["comparison"])
        self.assertEqual(rows["1988"]["camara_ids"], ["LCP:1988-01-21:58", "LCP:1988-12-22:59"])
        self.assertEqual(rows["1891"]["comparison"]["denominator"], 8)

    def test_independent_recount_from_result_urls_and_senate_number_fields(self):
        import json
        import re
        from zipfile import ZipFile

        expected = {1891: 8, 1920: 4, 1946: 12, 1970: 5, 1990: 2, 2005: 3,
                    2015: 5, 2020: 5, 2025: 13}
        months = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()
        with ZipFile(audit.DATA / "senate/annual-lists.zip") as senate, ZipFile(
            audit.DATA / "camara/yearly-search.zip"
        ) as camara:
            for year, count in expected.items():
                kind, slug = ("LEI-n", "lei") if year < 1960 else ("LCP", "leicomplementar")
                rows = json.loads(senate.read(f"{year}.json"))["ListaDocumento"]["documentos"]["documento"]
                senate_keys = {
                    (r["numero"], r.get("complemento") or "", r["dataassinatura"])
                    for r in rows if r["tipo"] == kind
                }
                links = re.findall(
                    rf'/legin/fed/[^"]*/{slug}-(\d+)(?:-([a-z]))?-(\d+)-([a-z]+)-{year}-\d+-norma-pl.html"',
                    camara.read(f"{year}.html").decode(),
                )
                camara_keys = {
                    (number, suffix.upper(), f"{int(day):02}/{months.index(month)+1:02}/{year}")
                    for number, suffix, day, month in links
                }
                self.assertEqual(len(camara_keys), count, year)
                self.assertEqual(camara_keys, senate_keys, year)
