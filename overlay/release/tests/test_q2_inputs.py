import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from overlay.release import q2_inputs


class OfficialDraw(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.candidate = self.root / "sp_estadual.jsonl"
        self.candidate.touch()
        self.xml = "<normas>" + "".join(
            f"<norma><idNorma>{i}</idNorma><idTipo>{'3' if i == 0 else '9'}</idTipo>"
            "<numero>123</numero></norma>" for i in range(66)
        ) + "</normas>"
        self.freeze(self.xml)
        self.archive = self.root / "archive"

    def freeze(self, xml):
        raw = xml.encode()
        (self.root / "normas.xml.gz").write_bytes(gzip.compress(raw))
        (self.root / "summary.json").write_text(json.dumps({
            "sha256": hashlib.sha256(raw).hexdigest(), "inventory_count": 66,
            "source_url": "https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/normas.xml",
            "tiers": {"A": 65},
        }))

    def run_draw(self, output):
        folder = self.root / output
        folder.mkdir()
        return q2_inputs.load_inputs(self.root, self.candidate, folder, self.archive)

    def test_independent_draw_binds_exact_bytes_and_preserves_gaps(self):
        _, empty = self.run_draw("empty")
        ids = [a["id_norma"] for a in empty]
        self.assertEqual(len(set(ids)), 60)
        self.assertNotIn("0", ids)
        self.assertTrue(all(a["candidate"] is None and a["unresolved"] for a in empty))
        source = "Diário".encode()
        sha = hashlib.sha256(source).hexdigest()
        blob = self.archive / "blobs" / sha[:2] / (sha + ".gz")
        blob.parent.mkdir(parents=True)
        blob.write_bytes(gzip.compress(source))
        row = dict(id="urn:a", id_norma=ids[-1], jurisdiction="br.sp.estadual",
                   source_id="sp_estadual", doc_type="lei", availability="full_text",
                   source_url="https://www.al.sp.gov.br", text="Art. 1º",
                   capture=dict(sha256=sha, role="original_text", media_type="text/html"))
        raw = json.dumps(row, ensure_ascii=False, separators=(", ", ": ")).encode() + b"\r\n"
        self.candidate.write_bytes(raw)
        binding, acts = self.run_draw("found")
        self.assertEqual([a["id_norma"] for a in acts], ids)
        self.assertEqual(binding["corpus_sha256"], hashlib.sha256(raw).hexdigest())
        last = acts[-1]
        self.assertEqual(last["line"], 1)
        self.assertEqual(last["row_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual((self.root / "found" / last["row_file"]).read_bytes(), raw)
        self.assertEqual((self.root / "found" / last["capture_file"]).read_bytes(), source)
        self.assertFalse(last["unresolved"])
        blob.unlink()
        _, missing = self.run_draw("no-source")
        self.assertTrue(missing[-1]["unresolved"])
        self.assertIsNone(missing[-1]["capture_file"])
        self.candidate.write_bytes(raw + raw)
        with self.assertRaisesRegex(ValueError, "duplic"):
            self.run_draw("duplicate")

    def test_secondary_capture_and_inventory_fallback(self):
        binding, sample = self.run_draw("first")
        uid = sample[0]["id_norma"]
        raw = b"JPEG test fixture"
        sha = hashlib.sha256(raw).hexdigest()
        url = "https://www.al.sp.gov.br/reproducao.jpg"
        key = hashlib.sha256(url.encode()).hexdigest()
        asset = self.archive / "assets" / key[:2] / (key + ".gz")
        asset.parent.mkdir(parents=True)
        asset.write_bytes(gzip.compress(raw))
        inventory_capture = dict(sha256=binding["inventory_sha256"], role="inventory")
        attachment = dict(sha256=sha, url=url, status="awaiting_transcription", media_type="image/jpeg")
        row = dict(id_norma=uid, source_id="sp_estadual", jurisdiction="br.sp.estadual",
                   doc_type="lei", availability="metadata_only", capture=inventory_capture,
                   official_body_capture=dict(sha256="a" * 64),
                   status_evidence=dict(capture=inventory_capture), attachment_captures=[attachment])
        self.candidate.write_text(json.dumps(row) + "\n")
        _, sample = self.run_draw("mixed")
        act = sample[0]
        self.assertEqual(act["status_capture_file"], act["capture_file"])
        self.assertEqual(gzip.decompress((self.root / "mixed" / act["capture_file"]).read_bytes()),
                         self.xml.encode())
        self.assertIsNone(act["body_capture_file"])
        self.assertEqual((self.root / "mixed" / act["attachment_files"][0]).read_bytes(), raw)
        self.assertTrue(any("sem transcrição" in gap for gap in act["unresolved"]))
        self.assertTrue(any("corpo oficial sem bytes" in gap for gap in act["unresolved"]))
        asset.write_bytes(gzip.compress(b"alterado"))
        _, sample = self.run_draw("changed")
        self.assertEqual(sample[0]["attachment_files"], [None])
        self.assertTrue(any("divergente" in gap for gap in sample[0]["unresolved"]))

    def test_inventory_tampering_and_repeated_official_id_rejected(self):
        (self.root / "normas.xml.gz").write_bytes(gzip.compress((self.xml + "\n").encode()))
        with self.assertRaisesRegex(ValueError, "SHA"):
            self.run_draw("tamper")
        self.freeze(self.xml.replace("<idNorma>3</idNorma>", "<idNorma>4</idNorma>"))
        with self.assertRaisesRegex(ValueError, "idNorma"):
            self.run_draw("duplicate")
