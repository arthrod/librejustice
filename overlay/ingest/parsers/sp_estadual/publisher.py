"""Publish consistent inventory-wide state snapshots while raster PDFs are verified."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import threading
import time

from . import pdf_jobs, result_cache
from .acquire import database_path


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def frozen_ledger(live, work):
    ready = work / "pending.sqlite"
    if ready.exists():
        return ready
    staged = work / "backup.sqlite"
    staged.unlink(missing_ok=True)
    with closing(sqlite3.connect(f"{live.resolve().as_uri()}?mode=ro", uri=True, timeout=60)) as source:
        with closing(sqlite3.connect(staged)) as backup:
            source.backup(backup)
    staged.replace(ready)
    return ready


def publish(root, inventory, output, work):
    frozen = frozen_ledger(database_path(root), work)
    queue = work / "pdf-jobs"
    completed = queue / "completed"
    inputs = {"inventory_sha256": digest(inventory), "ledger_sha256": digest(frozen),
              "reader_version": result_cache.reader_version(),
              "pdf_work_completed_ns": completed.stat().st_mtime_ns if completed.exists() else 0}
    token = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()[:24]
    edition = output / ("snapshot-" + token)
    receipt_path = edition / "coverage.json"
    if edition.exists() and (not (edition / ".alesp-publisher").is_file() or not receipt_path.is_file()):
        raise FileExistsError(f"Unrecognized state publication directory: {edition}")
    if not edition.exists():
        # Only this locked publisher creates or resumes this staging directory.
        stage = output / ".alesp-snapshot-in-progress"
        stage.mkdir(exist_ok=True)
        for leftover in stage.glob("tmp*"):
            if leftover.is_file():
                leftover.unlink()
        env = {**os.environ, "JL_ALESP_DATABASE": str(frozen), "JL_ALESP_DEFER_PDF_OCR": "1",
               "JL_ALESP_NORMALIZATION_CACHE": str(work / "normalized"), "JL_ALESP_PDF_QUEUE": str(queue)}
        text = stage / "sp_estadual.jsonl"
        result = subprocess.run([sys.executable, "-m", "overlay.ingest.parsers.sp_estadual.normalize",
                                 str(root), str(inventory), str(text)], env=env, stdout=subprocess.PIPE, check=True)
        counts = json.loads(result.stdout)
        receipt = {**inputs, "as_of": datetime.now(timezone.utc).isoformat(), "inventory": sum(counts.values()),
                   "verified_full_text": counts.get("verified", 0) + counts.get("previously_verified", 0),
                   "output_sha256": digest(text), "counts": counts}
        (stage / "coverage.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
        (stage / ".alesp-publisher").write_text("1\n")
        stage.replace(edition)
    temporary = output / ".next"
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(edition.name, target_is_directory=True)
    temporary.replace(output / "current")
    frozen.unlink()
    # Keep the current and prior generated editions. Original captures stay in the archive.
    editions = sorted((p for p in output.glob("snapshot-*") if p.is_dir() and not p.is_symlink()
                       and (p / ".alesp-publisher").is_file() and (p / "coverage.json").exists()), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in [p for p in editions if p != edition][1:]:
        shutil.rmtree(old)
    return json.loads(receipt_path.read_text())


def watch(root, inventory, output, work, interval, once):
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    with (work / "publisher.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stop = threading.Event()
        pdfs = threading.Thread(target=pdf_jobs.follow, args=(root, work / "pdf-jobs", stop), daemon=True)
        pdfs.start()
        try:
            while True:
                if inventory.is_file() and database_path(root).is_file():
                    print(json.dumps(publish(root, inventory, output, work), ensure_ascii=False), flush=True)
                    if once:
                        return
                    time.sleep(interval)
                elif once:
                    raise FileNotFoundError("The original inventory and acquisition ledger are required")
                else:
                    time.sleep(20)
        finally:
            stop.set()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("inventory", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("work", type=Path)
    cli.add_argument("--interval", type=int, default=1800)
    cli.add_argument("--once", action="store_true")
    args = cli.parse_args()
    watch(args.archive, args.inventory, args.output, args.work, max(60, args.interval), args.once)
