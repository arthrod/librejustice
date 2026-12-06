"""Publish all seven measured source files into one new private search DB.

Arguments are the X7 normalized snapshot and the directory of five normalized
state files from the PR/RJ and regional sample importers. Paths are read-only.
"""

import collections
import hashlib
import json
import platform
import sqlite3
import sys
import tempfile
from pathlib import Path

from measure import measure_phase

PILOT = ("federal", "sp_estadual")
STATES = ("pr_estadual", "rj_estadual", "ba_estadual", "mg_estadual", "rs_estadual")


def inventory(path):
    digest = hashlib.sha256()
    buckets = collections.Counter()
    seen = set()
    with path.open("rb") as rows:
        for line in rows:
            digest.update(line)
            row = json.loads(line)
            if row["source_id"] != path.stem or row["id"] in seen:
                raise ValueError(f"Source mismatch or duplicate in {path.name}")
            seen.add(row["id"])
            buckets[row["availability"]] += 1
    return {
        "sha256": digest.hexdigest(),
        "jsonl_bytes": path.stat().st_size,
        "availability": dict(buckets),
    }


def run(x7, states):
    with tempfile.TemporaryDirectory(prefix="lj-wave1-combined-") as tmp:
        root = Path(tmp)
        inputs = root / "inputs"
        inputs.mkdir()
        stats = {}
        for source in (*PILOT, *STATES):
            path = ((x7 if source in PILOT else states) / f"{source}.jsonl").resolve(
                strict=True
            )
            stats[source] = inventory(path)
            (inputs / path.name).symlink_to(path)
        metrics = measure_phase(root)
        expected = {
            source: info["availability"]["full_text"] for source, info in stats.items()
        }
        if metrics["indexed_full_rows"] != expected:
            raise ValueError("Published source counts disagree with input inventory")
        return {
            "inputs": stats,
            "sqlite": sqlite3.sqlite_version,
            "python": platform.python_version(),
            "platform": platform.platform(),
            **metrics,
        }


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), Path(sys.argv[2])), indent=2, sort_keys=True)
    )
