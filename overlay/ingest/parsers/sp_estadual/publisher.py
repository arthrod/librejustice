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
import tempfile
import uuid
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
    # A fresh SQLite backup and inventory copy belong to this attempt only.
    with tempfile.TemporaryDirectory(prefix=".alesp-input-", dir=work) as scratch:
        scratch = Path(scratch)
        inventory_copy = scratch / "inventory.jsonl"
        shutil.copyfile(inventory, inventory_copy)
        frozen = frozen_ledger(database_path(root), scratch)
        return publish_frozen(root, inventory_copy, output, work, frozen)


def sync(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish_frozen(root, inventory, output, work, frozen):
    ids = set()
    with inventory.open() as source:
        for line in source:
            key = str(json.loads(line)["id_norma"])
            if key in ids:
                raise ValueError("Duplicate inventory identity " + key)
            ids.add(key)
    with closing(sqlite3.connect(frozen)) as db:
        ledger_ids = {str(key) for key, in db.execute("SELECT id FROM acts")}
    if not ids or not ids.issubset(ledger_ids):
        raise ValueError("The acquisition ledger does not cover the inventory")
    current = output / "current"
    if current.is_symlink():
        target = current.readlink()
        if len(target.parts) != 1 or not target.name.startswith("snapshot-") or not (output / target / ".alesp-publisher").is_file():
            raise FileExistsError(f"Unrecognized publication link: {current}")
    elif current.exists():
        raise FileExistsError(f"Unrecognized publication path: {current}")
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
    if edition.exists():
        receipt = json.loads(receipt_path.read_text())
        artifact = edition / "sp_estadual.jsonl"
        if (any(receipt.get(k) != v for k, v in inputs.items()) or receipt.get("inventory") != len(ids)
                or not artifact.is_file() or digest(artifact) != receipt.get("output_sha256")):
            edition = output / (edition.name + "-" + uuid.uuid4().hex)
            receipt_path = edition / "coverage.json"
    if not edition.exists():
        stage = Path(tempfile.mkdtemp(prefix=".alesp-stage-", dir=output))
        env = {**os.environ, "JL_ALESP_DATABASE": str(frozen), "JL_ALESP_DEFER_PDF_OCR": "1",
               "JL_ALESP_NORMALIZATION_CACHE": str(work / "normalized"), "JL_ALESP_PDF_QUEUE": str(queue)}
        text = stage / "sp_estadual.jsonl"
        result = subprocess.run([sys.executable, "-m", "overlay.ingest.parsers.sp_estadual.normalize",
                                 str(root), str(inventory), str(text)], env=env, stdout=subprocess.PIPE, check=True)
        counts = json.loads(result.stdout)
        if sum(counts.values()) != len(ids):
            raise ValueError("Normalization count does not match the inventory")
        with inventory.open() as source, text.open() as result_rows:
            for expected, actual in zip(source, result_rows, strict=True):
                if str(json.loads(actual)["id_norma"]) != str(json.loads(expected)["id_norma"]):
                    raise ValueError("Normalization changed the inventory order")
        receipt = {**inputs, "as_of": datetime.now(timezone.utc).isoformat(), "inventory": sum(counts.values()),
                   "verified_full_text": counts.get("verified", 0) + counts.get("previously_verified", 0),
                   "output_sha256": digest(text), "counts": counts}
        (stage / "coverage.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
        (stage / ".alesp-publisher").write_text("1\n")
        for item in (text, stage / "coverage.json", stage / ".alesp-publisher", stage):
            sync(item)
        stage.replace(edition)
        sync(output)
    temporary = output / (".alesp-link-" + uuid.uuid4().hex)
    temporary.symlink_to(edition.name, target_is_directory=True)
    temporary.replace(current)
    sync(output)
    return json.loads(receipt_path.read_text())


def watch(root, inventory, output, work, interval, once):
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    with (output / ".alesp-publish.lock").open("a") as output_lock, (work / "publisher.lock").open("a") as lock:
        fcntl.flock(output_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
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
