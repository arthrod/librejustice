import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from overlay.ingest.parsers.sapl.inventory import inspect


class TierTests(unittest.TestCase):
    def test_publisher_labels_drive_tiers_and_survive_replay(self):
        labels = (
            ("Lei Ordinária", "3", "A"),
            ("LEI ORDINARIA", "9.974", "A"),
            ("EMENDA A CONSTITUICAO", "14", "A"),
            ("Lei", "4", "A"),
            ("Lei Complementar", "5", "A"),
            ("Constituição Estadual", "1", "A"),
            ("Emenda à Constituição Estadual", "12", "A"),
            ("Emenda Constitucional", "13", "A"),
            ("Decreto-Lei", "1", "B"),
            ("Decreto", "1.002", "B"),
            ("Decreto", "S/N", "C"),
            ("Decreto Legislativo", "12", "C"),
            ("Lei Delegada", "3", "C"),
            ("Resolução Legislativa", "11", "C"),
        )
        for uf in ("am", "al", "ro"):
            with self.subTest(uf=uf), TemporaryDirectory() as directory:
                root = Path(directory)
                rows = [
                    {"id": n, "ano": 2000, "tipo": n, "numero": number,
                     "__str__": f"{label} nº {number}, de 01 de maio de 2000"}
                    for n, (label, number, _) in enumerate(labels, 1)
                ]
                path = root / "1.json"
                path.write_text(json.dumps({
                    "pagination": {"page": 1, "total_entries": len(rows), "total_pages": 1,
                                   "start_index": 1, "end_index": len(rows)}, "results": rows,
                }))
                # A partial observation has tier counts for the records on disk.
                archive = root / "frozen"
                report, records = inspect(uf, root, freeze=archive)
                self.assertEqual(report.get("by_tier"), {"A": 8, "B": 2, "C": 4})
                self.assertEqual(inspect(uf, archive), (report, records))
                for row, (_, _, expected_tier) in zip(rows, labels):
                    single = json.loads(path.read_bytes())
                    single["pagination"].update(total_entries=1, end_index=1)
                    single["results"] = [row]
                    path.write_text(json.dumps(single))
                    counts = inspect(uf, root)[0]["by_tier"]
                    self.assertEqual(counts[expected_tier], 1, row["__str__"])
