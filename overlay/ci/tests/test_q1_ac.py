from collections import Counter
from pathlib import Path
import json
import shutil
import tempfile
import unittest

from overlay.ci.q1_ac import load


FREEZE = Path(__file__).resolve().parents[2] / "inventories/sapl/ac"


class AcreQ1Tests(unittest.TestCase):
    def test_complete_freeze_retains_every_id_and_the_anomalous_year(self):
        scope, rows = load(FREEZE)
        self.assertEqual(len(rows), 3736)
        self.assertEqual(len({row[0] for row in rows}), len(rows))
        self.assertEqual(Counter(row[1] for row in rows), {"A": 2366, "C": 1370})
        self.assertEqual(scope["by_tier"], {"A": 2366, "B": 0, "C": 1370})
        self.assertEqual(len(scope["page_sha256"]), 38)
        self.assertIn(("urn:jl:ac_estadual:sapl:2096", "C", 0, "8"), rows)

    def test_refuses_missing_page_despite_complete_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "freeze"
            shutil.copytree(FREEZE, root, ignore=shutil.ignore_patterns("11.json.gz"))
            with self.assertRaisesRegex(ValueError, "incomplete coverage"):
                load(root)

    def test_requires_hashes_from_the_final_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "freeze"
            shutil.copytree(FREEZE, root)
            path = root / "manifest.json"
            manifest = json.loads(path.read_bytes())
            manifest.pop("sha256")
            path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "page hashes"):
                load(root)
