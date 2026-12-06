"""Independent checks on the bounded act replayed from the complete DOE."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[3]
PROOF = ROOT / "overlay/verification/ro_publication.json"


class RondoniaPublication(unittest.TestCase):
    def test_replay_pinned_law(self):
        self.assertTrue(PROOF.is_file(), "missing offline RO publication proof")
        from overlay.verification.ro_publication import replay

        proof = replay(ROOT)
        self.assertEqual(proof, json.loads(PROOF.read_bytes()))
        self.assertEqual((proof["sapl_id"], proof["law_number"], proof["protocol"]),
                         (12085, "1233", "0049364449"))
        self.assertEqual((proof["gazette_issue"], proof["law_date"], proof["publication_date"]),
                         (100, "2024-06-04", "2024-06-04"))
        self.assertEqual([article["number"] for article in proof["articles"]], [1, 2, 3])
        self.assertIn("Parágrafo único.", proof["articles"][0]["text"])
        self.assertTrue(proof["articles"][1]["text"].endswith("Tribunal de Contas do Estado de Rondônia."))
        self.assertTrue(proof["articles"][2]["text"].endswith("data de sua publicação."))
        self.assertNotIn("Palácio do Governo", proof["articles"][2]["text"])
        self.assertNotIn("1.232", proof["act_text"])
        self.assertEqual(proof["annexes"], [])

    def test_reject_mismatched_record_and_unreviewed_annex(self):
        from overlay.verification.ro_publication import extract

        proof = json.loads(PROOF.read_bytes())
        page = json.loads((ROOT / proof["sources"]["sapl_page"]["path"]).read_bytes())
        record, = [row for row in page["results"] if row["id"] == 12085]
        # Exercise the boundaries already observed on the first gazette page.
        selected = "\n".join(("Porto Velho, 4 de junho de 2024 Edição 100", proof["act_text"],
                              "LEI COMPLEMENTAR N° 1.232, DE 4 DE JUNHO DE 2024."))
        for field, changed, message in (
            ("data_publicacao", "2024-06-05", "masthead"),
            ("veiculo_publicacao", "D.O.E nº 101", "masthead"),
            ("data", "2024-06-05", "heading"),
            ("texto_integral", "other.pdf", "protocol"),
            ("ementa", "Another act", "summary"),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, message):
                extract(selected, {**record, field: changed})
        appended = selected.replace("Protocolo ", "ANEXO I\nProtocolo ")
        with self.assertRaisesRegex(ValueError, "Unreviewed material"):
            extract(appended, record)
