"""Run the two state imports with a private store and fresh process per phase.

Run with the interpreter dependencies listed in README.md. The argument is a
read-only checkout of the pinned importer revision, including its capture files.
"""
import argparse
import hashlib
import json
import multiprocessing
import os
import platform
import resource
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

REVISION = "6581b16042814aa9eeaac64034a64e0496ff974d"
PORTAL_REVISION = "4d42f164a2d34cc9853eeebe4ea82cf2e2af0efc"
SHEETS = (("LEIS ", 2, 0), ("LEI COMPLEMENTAR", 3, 1))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def database_sizes(db, path):
    sizes = dict(db.execute("SELECT name,sum(pgsize) FROM dbstat GROUP BY name"))
    return {"database_bytes": path.stat().st_size, "object_bytes": sizes}


def ingest(source, work, stage):
    from overlay.ingest.core.runner import REPO_ROOT, run_ingest

    store = work / source
    historic = source == "rj_1975" or stage in ("backfill", "replay_backfill")
    source_id = "rj_estadual" if source in ("rj_1975", "rj_backfill") else source
    raw = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975" if historic else None
    code, report = run_ingest(source_id=source_id, store_dir=store, raw_input=raw)
    if code:
        raise RuntimeError(report)
    fields = ("full_text", "metadata_only", "failed_records", "new", "duplicate",
              "updated", "store_count", "inventory_count", "invalid_ratio_threshold", "status")
    corpus = store / f"{source_id}.jsonl"
    return {**{key: report[key] for key in fields}, "exit_code": code,
            "corpus_bytes": corpus.stat().st_size if corpus.exists() else 0,
            "corpus_sha256": digest(corpus) if corpus.exists() else None}


def build_index(source, work):
    from overlay.loader.corpus import VALIDATOR
    from overlay.loader.snapshot import snapshot

    path = snapshot(work / source, work / "indexes", VALIDATOR.validate)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return {**database_sizes(db, path),
                "indexed_rows": db.execute("SELECT count(*) FROM docs").fetchone()[0]}


def cell(value):
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def register(repo, work):
    from openpyxl import load_workbook

    raw = repo / "overlay/fixtures/raw/rj_estadual"
    path = raw / "casa_civil_register.xlsx"
    receipt = json.loads((raw / "casa_civil_register.receipt.json").read_text())
    if digest(path) != receipt["sha256"]:
        raise ValueError("Workbook digest differs from the publisher capture receipt")
    dest = work / "register.sqlite"
    book = load_workbook(path, read_only=True, data_only=True)
    with closing(book), closing(sqlite3.connect(dest)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS observation (
            sheet TEXT, row_number INTEGER, identifier TEXT, payload TEXT,
            PRIMARY KEY (sheet,row_number))""")
        db.execute("CREATE INDEX IF NOT EXISTS by_identifier ON observation(sheet, identifier)")
        missing = 0
        for sheet, start, idx in SHEETS:
            for number, row in enumerate(book[sheet].iter_rows(min_row=start, values_only=True), start):
                if row[idx] is None or not str(row[idx]).strip():
                    missing += int(any(str(x).strip() for x in row[idx+1:] if x is not None))
                    continue
                payload = json.dumps([cell(x) for x in row], ensure_ascii=False, separators=(",", ":"))
                db.execute("""INSERT INTO observation VALUES (?,?,?,?)
                              ON CONFLICT(sheet,row_number) DO UPDATE
                              SET identifier=excluded.identifier,payload=excluded.payload
                              WHERE observation.payload != excluded.payload""",
                           (sheet, number, str(row[idx]), payload))
        db.commit()
        return {**database_sizes(db, dest), "changed_rows": db.total_changes,
                "identified_rows_by_sheet": dict(db.execute("SELECT sheet,count(*) FROM observation GROUP BY sheet")),
                "unidentified_nonempty_rows": missing, "source_sha256": receipt["sha256"],
                "source_bytes": path.stat().st_size}


def portal_inventory(repo):
    from overlay.ingest.parsers.rj_estadual.pagination import enumerate_pages

    root = repo / "overlay/inventories/rj_estadual/ordinary-index"
    survey = enumerate_pages(root, limit=16)
    rows = survey.pop("records")
    evidence = json.loads((root / "summary.json").read_bytes())
    if any(evidence[k] != v for k, v in survey.items()):
        raise ValueError("Portal replay differs from the frozen inventory summary")
    acts = json.loads((repo / "overlay/fixtures/raw/rj_estadual/1975/index.json").read_bytes())
    return {**survey, "compressed_pages_bytes": sum(p.stat().st_size for p in (root / "blobs").glob("*.gz")),
            "receipts_bytes": sum(p.stat().st_size for p in (root / "receipts").glob("*.json")),
            "overlapping_1975_capture_ids": sorted(acts.keys() & rows.keys()),
            "records_sha256": hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()}


def worker(phase, repo, work, receipt):
    sys.path.insert(0, str(repo))
    start = time.perf_counter()
    if phase.startswith("portal"):
        result = portal_inventory(repo)
    elif phase.startswith("register"):
        result = register(repo, work)
    elif "index" in phase:
        result = build_index(phase.split(".")[0], work)
    else:
        source, stage = phase.split(".")
        result = ingest(source, work, stage)
    elapsed = time.perf_counter() - start
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    receipt.write_text(json.dumps({**result, "elapsed_seconds": round(elapsed, 6),
                                   "peak_rss_bytes": rss if sys.platform == "darwin" else rss * 1024}))


def main(repo, mode):
    revision = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
    if revision != (PORTAL_REVISION if mode == "portal" else REVISION) or subprocess.call(["git", "-C", repo, "diff", "--quiet", "HEAD", "--", "overlay"]):
        raise ValueError("Use a clean checkout of the pinned overlay")
    import importlib.metadata as metadata
    result = {"revision": revision, "platform": platform.platform(), "python": platform.python_version(),
              "sqlite": sqlite3.sqlite_version, "dependencies": {k: metadata.version(k) for k in
              ("jsonschema", "PyYAML", "openpyxl")}, "phases": {}}
    if mode == "portal":
        phases = ["portal.scan", "portal.rescan"]
    elif mode == "backfill":
        phases = [f"rj_backfill.{stage}" for stage in
                  ("import", "index", "backfill", "index_after_backfill", "replay_backfill", "index_after_replay")]
    else:
        sources = ("rj_1975",) if mode == "historic" else ("pr_estadual", "rj_estadual")
        phases = [f"{source}.{stage}" for source in sources
                  for stage in ("import", "index", "refresh", "index_after_refresh")]
        if mode != "historic":
            phases.extend(("register.import", "register.refresh"))
    with tempfile.TemporaryDirectory(prefix="lj-wave1-pr-rj-") as temporary:
        work = Path(temporary).resolve()
        for phase in phases:
            receipt = work / f"{phase}.json"
            process = multiprocessing.get_context("spawn").Process(target=worker, args=(phase, repo, work, receipt))
            process.start()
            process.join()
            if process.exitcode:
                raise RuntimeError(f"{phase} failed with status {process.exitcode}")
            result["phases"][phase] = json.loads(receipt.read_text())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    os.umask(0o077)
    sys.dont_write_bytecode = True
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--portal-only", action="store_const", dest="mode", const="portal", help="Replay sixteen ALERJ catalog pages")
    mode.add_argument("--historic-only", action="store_const", dest="mode", const="historic", help="Measure the two captured 1975 ALERJ acts")
    mode.add_argument("--backfill-only", action="store_const", dest="mode", const="backfill", help="Add two historic ALERJ captures to the initial 2024 act")
    args = parser.parse_args()
    main(args.repo.resolve(), args.mode)
