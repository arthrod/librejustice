import json
import tempfile
import unittest
from pathlib import Path

from overlay.release import gate
from overlay.release.q2_gate_link import write_gate_link


class Q2GateLinkTests(unittest.TestCase):
    def test_handoff_binds_ordered_official_ids_and_preserves_authority(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            existing = root / "sp_estadual.review.json"
            existing.write_bytes(b"independently held reviewer file")
            ids = [str(number) for number in range(1, 61)]
            write_gate_link(root, corpus_sha256="a" * 64, inventory_sha256="b" * 64,
                            sampled_ids=ids)
            link = json.loads((root / "vinculo-q2.json").read_text())
            self.assertEqual(link["official_sample_ids"], ids)
            self.assertEqual(link["corpus_sha256"], "a" * 64)
            self.assertEqual(link["official_inventory_sha256"], "b" * 64)
            with self.assertRaisesRegex(ValueError, "pending"):
                gate.authorize({}, link)
            self.assertEqual(existing.read_bytes(), b"independently held reviewer file")
            instructions = (root / "vinculo-q2.md").read_text()
            self.assertIn("overlay.release.gate", instructions)
            self.assertIn("sp_estadual.review.json", instructions)
            self.assertIn(link["corpus_sha256"], instructions)

    def test_rejects_replacement_or_repeated_act(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for ids in (["1"] * 60, [str(i) for i in range(59)]):
                with self.assertRaises(ValueError):
                    write_gate_link(root, corpus_sha256="a" * 64,
                                    inventory_sha256="b" * 64, sampled_ids=ids)
            self.assertFalse(list(root.iterdir()))
