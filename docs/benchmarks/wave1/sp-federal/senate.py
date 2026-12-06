"""Replay the nine Senate annual lists offline and match overlapping pilot acts.

Use the same environment as measure.py and pass the final X7 federal.jsonl.
"""

import hashlib
import json
import re
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def measure(pilot):
    from overlay.ingest.parsers.federal.senate_acquisition import DATA

    with tempfile.TemporaryDirectory(prefix="lj-wave1-senate-") as tmp:
        root = Path(tmp)
        started = time.perf_counter()
        subprocess.run(
            [
                sys.executable,
                "-m",
                "overlay.ingest.parsers.federal.senate_acquisition",
                str(root),
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        elapsed = time.perf_counter() - started
        rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        summary = (root / "summary.json").read_bytes()
        assert summary == (DATA / "acquisition-summary.json").read_bytes()
        ledger = (root / "acts.jsonl").read_bytes()
        report = json.loads(summary)
        assert report["ledger_sha256"] == hashlib.sha256(ledger).hexdigest()
        rows = [json.loads(raw) for raw in ledger.splitlines()]
        senate_ids = {row["senate_id"] for row in rows}
        assert len(senate_ids) == len(rows) == report["acts"]
        matches = {}
        pilot_rows = [json.loads(raw) for raw in pilot.read_bytes().splitlines()]
        for row in pilot_rows:
            if row["date"][:4] in report["years"]:
                match = re.search(
                    r"^https://legis\.senado\.leg\.br/norma/(\d+)(?:/|$)",
                    row["source_url"],
                )
                assert match and match[1] in senate_ids
                matches[row["id"]] = match[1]
        return {
            "years": sorted(report["years"]),
            "distinct_senate_ids": len(rows),
            "raw_annual_rows": json.loads((DATA / "summary.json").read_bytes())[
                "raw_rows"
            ],
            "buckets": report["tiers"],
            "output_ledger_bytes": len(ledger),
            "output_ledger_sha256": report["ledger_sha256"],
            "summary_bytes": len(summary),
            "inputs": {
                name: {
                    "bytes": (DATA / name).stat().st_size,
                    "sha256": hashlib.sha256((DATA / name).read_bytes()).hexdigest(),
                }
                for name in ("annual-lists.zip", "acquisition-captures.zip")
            },
            "offline_acquisition_wall_seconds": elapsed,
            "offline_acquisition_peak_rss_bytes": int(
                rss if sys.platform == "darwin" else rss * 1024
            ),
            "pilot_in_inventory_years_senate_ids": matches,
            "pilot_sha256": hashlib.sha256(pilot.read_bytes()).hexdigest(),
        }


if __name__ == "__main__":
    print(json.dumps(measure(Path(sys.argv[1])), indent=2, sort_keys=True))
