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

    def test_replay_rejects_incomplete_poppler_extraction(self):
        from unittest.mock import patch
        from overlay.verification.ro_publication import replay

        proof = json.loads(PROOF.read_bytes())
        truncated = proof["act_text"].replace("e as regras inerentes à responsabilidade fiscal.", "")
        page = "\n".join(("Porto Velho, 4 de junho de 2024 Edição 100", truncated,
                          "LEI COMPLEMENTAR N° 1.232, DE 4 DE JUNHO DE 2024."))
        with patch("overlay.verification.ro_publication.subprocess.run") as poppler:
            poppler.return_value.stdout = page.encode()
            with self.assertRaisesRegex(ValueError, "reviewed"):
                replay(ROOT)

    def test_reject_conflicting_specimen(self):
        from overlay.verification.ro_publication import verified_publication

        proof = json.loads(PROOF.read_bytes())
        records = json.loads((ROOT / proof["sources"]["sapl_page"]["path"]).read_bytes())["results"]
        record, = [row for row in records if row["id"] == 12085]
        for changes in ({"id": 12086, "link_detail_backend": "/norma/12086"},
                        {"veiculo_publicacao": "D.O.E nº 101"}, {"ano": 2025},
                        {"pagina_inicio_publicacao": 8}, {"observacao": "Ver Anexo II"}):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "identity"):
                verified_publication({**record, **changes}, ROOT)

    def test_swapped_pdf_and_matching_replacement_receipt_are_rejected(self):
        from hashlib import sha256
        from tempfile import TemporaryDirectory
        from overlay.verification.ro_publication import replay

        with TemporaryDirectory() as folder:
            root = Path(folder)
            proof = root / PROOF.relative_to(ROOT)
            proof.parent.mkdir(parents=True)
            proof.write_bytes(PROOF.read_bytes())
            manifest = Path("overlay/manifests/state-sources.json")
            survey = json.loads((ROOT / manifest).read_bytes())
            source, = [row for row in survey if row["uf"] == "RO"]
            original = source["sample"]
            pdf = root / original["path"]
            pdf.parent.mkdir(parents=True)
            pdf.write_bytes((ROOT / "overlay/fixtures/raw/sapl/ac/sample.pdf").read_bytes())
            (root / manifest.parent).mkdir(parents=True)
            (root / source["sapl_page"]["path"]).write_bytes((ROOT / source["sapl_page"]["path"]).read_bytes())
            (root / manifest).write_text(json.dumps(survey))
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                replay(root)
            original["sha256"] = sha256(pdf.read_bytes()).hexdigest()
            (root / manifest).write_text(json.dumps(survey))
            with self.assertRaisesRegex(ValueError, "reviewed gazette"):
                replay(root)
