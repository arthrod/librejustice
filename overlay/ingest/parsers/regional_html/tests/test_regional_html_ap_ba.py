import gzip
import unittest
from pathlib import Path

from overlay.ingest.parsers.regional_html import ap, ba

RAW = Path(__file__).resolve().parents[4] / "fixtures/raw"


class PinnedHTMLTests(unittest.TestCase):
    def test_amapa_consolidated_text_keeps_repeal_evidence(self):
        content = (RAW / "ap_estadual_e1/lei_0066_1993.html").read_bytes()
        result = ap.extract(content)
        articles = {a["number"]: a["text"] for a in result["articles"]}
        self.assertEqual(281, len(articles))
        self.assertEqual("Art. 31.", articles["31"])
        notes = {a["number"]: a.get("editorial_notes", []) for a in result["articles"]}
        self.assertIn("revogado pela Lei nº 0129", notes["31"][0])
        self.assertTrue(notes["275"])
        self.assertNotIn("redação", articles["275"].lower())
        self.assertNotIn("A posse dar-se-á", articles["31"])
        self.assertIn("Os Poderes Executivo", articles["275"])
        self.assertNotIn("pessoal do Fisco", articles["275"])
        self.assertIn("Revogam-se as disposições em contrário.", articles["278"])
        self.assertNotIn("Fax:", result["text"])
        for replacement in (b"DE 04 DE MAIO", b"DE 03 DE JUNHO"):
            with self.assertRaises(ValueError):
                ap.extract(content.replace(b"DE 03 DE MAIO", replacement))
        with self.assertRaises(ValueError):
            ap.extract(content[: content.index(b"Macap&aacute;, 03 de maio")])

    def test_bahia_preserves_embedded_quotation_and_terminal_clause(self):
        content = gzip.decompress(
            (RAW / "ba_estadual/lei_14800_2024.html.gz").read_bytes()
        )
        result = ba.extract(content)
        articles = {a["number"]: a["text"] for a in result["articles"]}
        self.assertEqual(list(map(str, range(1, 12))), list(articles))
        self.assertIn('"Art. 2º - ...', articles["9"])
        self.assertIn("§ 4º", articles["5"])
        self.assertIn("entra em vigor", articles["11"])
        self.assertNotIn("white-space", result["text"])
        with self.assertRaises(ValueError):
            ba.extract(content.replace(b"DE 17 DE DEZEMBRO", b"DE 18 DE DEZEMBRO"))
        with self.assertRaises(ValueError):
            ba.extract(content.replace(b"Art. 8", b"Texto 8"))
