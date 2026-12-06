import hashlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class LocalPacket(unittest.TestCase):
    def test_manifest_covers_nested_evidence_and_form(self):
        from overlay.release.q2_sp import write_checksums

        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "fontes").mkdir()
            (out / "fontes" / "1.html").write_bytes(b"\x00\xff")
            (out / "respostas-pendentes.md").write_bytes(b"pendente\n")
            write_checksums(out)
            expected = [
                hashlib.sha256((out / name).read_bytes()).hexdigest() + "  " + name
                for name in ["fontes/1.html", "respostas-pendentes.md"]
            ]
            self.assertEqual((out / "SHA256SUMS").read_text().splitlines(), expected)

    def test_existing_output_is_preserved(self):
        from overlay.release.q2_sp import generate

        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            form = out / "respostas-pendentes.md"
            form.write_bytes(b"anotacoes")
            with self.assertRaises(FileExistsError):
                generate(out, out, out, out)
            self.assertEqual(form.read_bytes(), b"anotacoes")

    def test_offline_packet_includes_frozen_inventory_and_keeps_missing_rows(self):
        import gzip
        import json

        from overlay.release.q2_sp import generate

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            inventory = root / "s1"
            inventory.mkdir()
            raw = ("<normas>" + "".join(
                f"<norma><idNorma>{i}</idNorma><idTipo>9</idTipo><numero>{i}</numero></norma>"
                for i in range(1, 61)) + "</normas>").encode()
            capture = gzip.compress(raw)
            (inventory / "normas.xml.gz").write_bytes(capture)
            (inventory / "summary.json").write_text(json.dumps(dict(
                sha256=hashlib.sha256(raw).hexdigest(), inventory_count=60, tiers={"A": 60},
                source_url="https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/normas.xml")))
            candidate = root / "sp_estadual.jsonl"
            candidate.touch()
            out = root / "packet"
            generate(inventory, candidate, root, out)
            receipt = json.loads((out / "recibo.json").read_bytes())
            reference = hashlib.sha256(raw).hexdigest()
            expected_order = sorted((str(i) for i in range(1, 61)), key=lambda uid:
                                    hashlib.sha256(f"Q2-SP-v1/{reference}/{uid}".encode()).digest())
            gate_link = json.loads((out / "vinculo-q2.json").read_bytes())
            self.assertEqual(gate_link["official_sample_ids"], expected_order)
            self.assertEqual(receipt["linhas_candidatas_ausentes"], 60)
            self.assertEqual(receipt["atos_com_lacunas"], 60)
            self.assertEqual(receipt["decisao"], "pendente")
            self.assertEqual((out / "inventario-s1/normas.xml.gz").read_bytes(), capture)
            self.assertTrue((out / "caderno.html").is_file())
            self.assertTrue((out / "respostas-pendentes.md").is_file())
            self.assertFalse(list(out.glob("*.review.json")))
