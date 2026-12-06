"""Measure the overlay's real SQLite/FTS publisher on two frozen SP/federal snapshots.

Run from the repository root with PYTHONPATH=. and jsonschema and PyYAML installed.
Arguments: older snapshot directory, newer snapshot directory. Writes JSON to stdout.
"""

import collections
import hashlib
import json
import platform
import resource
import sqlite3
import subprocess
import sys
import tempfile
import time
from importlib.metadata import version
from pathlib import Path

SOURCES = ("federal", "sp_estadual")


def scan(generation):
    stats = {}
    ids = {}
    for source in SOURCES:
        digest = hashlib.sha256()
        by_status = collections.defaultdict(collections.Counter)
        with (generation / f"{source}.jsonl").open("rb") as lines:
            for raw in lines:
                digest.update(raw)
                doc = json.loads(raw)
                key = (source, doc["id"])
                if key in ids:
                    raise ValueError(f"Duplicate ID in {source}: {doc['id']}")
                ids[key] = hashlib.sha256(raw).digest()
                count = by_status[doc["availability"]]
                count.update(
                    rows=1,
                    jsonl_bytes=len(raw),
                    text_utf8_bytes=len(doc["text"].encode()),
                )
        report = json.loads((generation / "reports" / f"{source}.json").read_text())
        assert digest.hexdigest() == report["snapshot_sha256"], source
        assert by_status["full_text"]["rows"] == report["full_text"], source
        assert (
            by_status.get("metadata_only", {}).get("rows", 0) == report["metadata_only"]
        ), source
        stats[source] = {"sha256": digest.hexdigest(), "availability": by_status}
    return stats, ids


def publish(root):
    from overlay.loader.corpus import VALIDATOR
    from overlay.loader.snapshot import snapshot

    start = time.perf_counter()
    path = snapshot(root / "inputs", root / "state", VALIDATOR.validate)
    elapsed = time.perf_counter() - start
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(
        json.dumps(
            {
                "publisher_seconds": elapsed,
                "publisher_peak_rss_bytes": int(
                    rss if sys.platform == "darwin" else rss * 1024
                ),
                "db_name": path.name,
            }
        )
    )


def inspect(path):
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        # dbstat accounts for each B-tree's allocated pages, including overflow.
        allocation = dict(
            db.execute("SELECT name,sum(pgsize) FROM dbstat GROUP BY name")
        )
        by_source = dict(
            db.execute(
                "SELECT json_extract(payload,'$.source_id'), count(*) "
                "FROM docs GROUP BY 1"
            )
        )
        indexed = db.execute("SELECT count(*) FROM terms_docsize").fetchone()[0]
        assert indexed == sum(by_source.values())
        return {
            "sqlite_file_bytes": path.stat().st_size,
            "object_bytes": allocation,
            "fts_bytes": sum(
                v for k, v in allocation.items() if k.startswith("terms_")
            ),
            "indexed_full_rows": by_source,
            "fts_docsize_rows": indexed,
        }


def measure_phase(root):
    cmd = [sys.executable, __file__, "--publish", str(root)]
    started = time.perf_counter()
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as proc:
        peak = 0
        while proc.poll() is None:
            sizes = []
            for path in (root / "state").rglob("*"):
                try:
                    if path.is_file():
                        sizes.append(path.stat().st_size)
                except FileNotFoundError:
                    pass
            peak = max(peak, sum(sizes))
            time.sleep(0.2)
        output = proc.communicate()[0]
        if proc.returncode:
            raise subprocess.CalledProcessError(proc.returncode, cmd)
    elapsed = time.perf_counter() - started
    metrics = json.loads(output)
    db = root / "state" / "ingest" / metrics.pop("db_name")
    metrics.update(inspect(db))
    metrics.update(
        observed_peak_state_file_bytes=max(peak, db.stat().st_size),
        subprocess_wall_seconds=elapsed,
    )
    return metrics


def run(before, after):
    result = {
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "jsonschema": version("jsonschema"),
        "platform": platform.platform(),
        "phases": [],
    }
    with tempfile.TemporaryDirectory(prefix="lj-wave1-") as tmp:
        root = Path(tmp)
        inputs = root / "inputs"
        inputs.mkdir()
        previous = None
        for generation in (before, after):
            generation = generation.resolve(strict=True)
            stats, ids = scan(generation)
            delta = {}
            if previous is not None:
                for source in SOURCES:
                    old = {key for key in previous if key[0] == source}
                    new = {key for key in ids if key[0] == source}
                    delta[source] = {
                        "added": len(new - old),
                        "removed": len(old - new),
                        "changed_serialized_rows": sum(
                            previous[key] != ids[key] for key in old & new
                        ),
                    }
            for source in SOURCES:
                name = f"{source}.jsonl"
                replacement = inputs / f"{name}.next"
                replacement.symlink_to(generation / name)
                replacement.replace(inputs / name)
            print(f"Publishing {generation.name}", file=sys.stderr, flush=True)
            metrics = measure_phase(root)
            for source in SOURCES:
                assert (
                    metrics["indexed_full_rows"][source]
                    == stats[source]["availability"]["full_text"]["rows"]
                )
            result["phases"].append(
                {
                    "snapshot": generation.name,
                    "inputs": stats,
                    "delta_from_previous": delta,
                    **metrics,
                }
            )
            previous = ids
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    if sys.argv[1] == "--publish":
        publish(Path(sys.argv[2]))
    else:
        run(Path(sys.argv[1]), Path(sys.argv[2]))
