"""Measure the three captured acts with independent importer processes on macOS/Linux."""
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
import tempfile
import time


def digest(data):
    return hashlib.sha256(data).hexdigest()


def measured(args, root, private):
    # wait4 returns this command's resource usage, even when a preceding source was larger.
    with tempfile.TemporaryFile(dir=private) as output:
        start = time.perf_counter()
        child = subprocess.Popen(
            [sys.executable, *args], cwd=root, stdout=output,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(root)),
        )
        _, status, usage = os.wait4(child.pid, 0)
        seconds = time.perf_counter() - start
        child.returncode = os.waitstatus_to_exitcode(status)
        output.seek(0)
        payload = json.load(output)
        if child.returncode:
            raise ValueError(payload)
        return payload, {
            "seconds": round(seconds, 6),
            "max_rss_bytes": usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
        }


def run(root, private):
    store = private / "store"
    state = private / "state"
    rows = json.loads((root / "overlay/manifests/state-sources.json").read_text())
    inputs = {}
    samples = {row["uf"]: row["sample"] for row in rows if row["uf"] in {"BA", "MG", "RS"}}
    for uf, sample in samples.items():
        path = root / sample["path"]
        file = path.read_bytes()
        decoded = gzip.decompress(file) if path.suffix == ".gz" else file
        if digest(decoded) != sample["sha256"]:
            raise ValueError(f"Invalid capture for {uf}")
        inputs[uf] = {**sample, "file_bytes": len(file), "decoded_bytes": len(decoded),
                      "file_sha256": digest(file)}
    phases = {}
    for phase in ("initial", "unchanged_replay"):
        sources = {}
        for uf in ("BA", "MG", "RS"):
            source = uf.lower() + "_estadual"
            report, resources = measured(
                ["-m", "overlay.ingest.core", "--source", source, "--store-dir", str(store)],
                root, private,
            )
            path = store / (source + ".jsonl")
            raw = path.read_bytes()
            doc = json.loads(raw)
            if (doc["availability"] != "full_text" or not doc["articles"]
                    or doc["capture"]["sha256"] != samples[uf]["sha256"]
                    or report["new"] != int(phase == "initial")
                    or report["duplicate"] != int(phase == "unchanged_replay")):
                raise ValueError(f"{phase} {uf} failed checks")
            keys = ("inventory_count", "full_text", "metadata_only", "new", "updated",
                    "duplicate", "failed", "coverage_ratio")
            sources[uf] = {**resources, **{key: report[key] for key in keys},
                           "id": doc["id"], "articles": len(doc["articles"]),
                           "text_utf8_bytes": len(doc["text"].encode()),
                           "jsonl_bytes": len(raw), "jsonl_sha256": digest(raw)}
            if phase == "unchanged_replay" and (
                sources[uf]["jsonl_sha256"] != phases["initial"]["sources"][uf]["jsonl_sha256"]
            ):
                raise ValueError(f"Changed corpus on replay: {uf}")
        snapshot_script = (
            "from overlay.loader.corpus import VALIDATOR, snapshot\n"
            "import sys,json\n"
            "print(json.dumps(str(snapshot(sys.argv[1], sys.argv[2], VALIDATOR.validate))))"
        )
        dbpath, lookup = measured(["-c", snapshot_script, str(store), str(state)], root, private)
        with sqlite3.connect(Path(dbpath).as_uri() + "?mode=ro", uri=True) as db:
            pages = dict(db.execute("SELECT name,sum(pgsize) FROM dbstat GROUP BY name"))
            indexed = [r[0] for r in db.execute("SELECT id FROM docs ORDER BY id")]
            hits = db.execute("SELECT count(*) FROM terms WHERE terms MATCH 'Art'").fetchone()[0]
        if indexed != sorted(v["id"] for v in sources.values()) or hits != 3:
            raise ValueError("Search index lost sample documents")
        phases[phase] = {
            "sources": sources, "snapshot": {**lookup, "indexed_rows": len(indexed),
                "fts_art_hits": hits, "database_bytes": Path(dbpath).stat().st_size,
                "fts_shadow_bytes": sum(v for k, v in pages.items() if k.startswith("terms_")),
                "page_bytes_by_object": pages},
            "store_logical_bytes_including_reports": sum(p.stat().st_size
                                                         for p in store.rglob("*") if p.is_file()),
        }
    return {"utc": datetime.now(timezone.utc).isoformat(), "platform": platform.platform(),
            "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
            "pdftotext": subprocess.run(["pdftotext", "-v"], capture_output=True,
                                       text=True, check=True).stderr.splitlines()[0],
            "inputs": inputs, "phases": phases}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="Checkout with BA/MG/RS manifests and fixtures")
    args = parser.parse_args()
    if sys.platform not in {"darwin", "linux"}:
        parser.error("Use macOS or Linux for wait4 RSS units")
    with tempfile.TemporaryDirectory(prefix="lj609-samples-") as tmp:
        print(json.dumps(run(args.repo.resolve(), Path(tmp)), indent=2, ensure_ascii=False))
