"""Check that the registry's scoped counts agree with all three offline replays."""
import csv
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]


class StateBulkInventories(unittest.TestCase):
    def test_registered_subsets_match_frozen_replays(self):
        rows = json.loads((ROOT / "overlay/manifests/state-sources.json").read_bytes())
        for state in ("BA", "MG", "RS"):
            with self.subTest(state=state):
                row = next(row for row in rows if row["uf"] == state)
                review = ROOT / row["bulk_inventory_review"]
                self.assertTrue(review.is_file())
                result = subprocess.check_output([sys.executable, review.parent / "replay.py"])
                if state == "MG":
                    self.assertEqual(result, (review.parent / "acts.csv").read_bytes())
                    acts = list(csv.DictReader(io.StringIO(result.decode())))
                    self.assertEqual(len(acts), row["filtered_result"]["count"])
                    year_paths = {act["first_href"] for act in acts if act["year"] == "2024"}
                    self.assertEqual(year_paths, set(row["partial_inventory"]["act_paths"]))
                elif state == "BA":
                    directory = json.loads(result)
                    self.assertEqual(directory["numbered_entries"], row["partial_inventory"]["count"])
                    self.assertEqual(directory["directory_entries"], row["filtered_result"]["count"])
                else:
                    summary = json.loads(result)
                    self.assertEqual(len(summary["gazette"]["acts"]), row["partial_inventory"]["count"])
                    self.assertEqual(summary["archive"]["unique_shelf_ids"], row["filtered_result"]["count"])
                self.assertIsNone(row["count"])
                self.assertIsNone(row["count_source"])
