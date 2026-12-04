"""Resumable full-content refresh from the verified Prefeitura inventory JSONL."""
import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import NamedTemporaryFile
import zlib

from jsonschema import Draft202012Validator
import yaml

from overlay.ingest.parsers.sp_municipal import full_text, parser

MANIFEST = parser.REPO_ROOT / "overlay/manifests/sp_municipal.yaml"


def _initialize(db, inventory):
    db.execute("CREATE TABLE IF NOT EXISTS snapshot(digest TEXT PRIMARY KEY)")
    db.execute("""CREATE TABLE IF NOT EXISTS acts(
        id TEXT PRIMARY KEY, item TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
        body BLOB, error TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS by_status ON acts(status)")
    with inventory.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    existing = db.execute("SELECT digest FROM snapshot").fetchone()
    if existing:
        if existing[0] != digest:
            raise ValueError("Inventory changed: use a new snapshot directory")
        return
    with db, inventory.open() as stream:
        for line in stream:
            item = json.loads(line)
            if item.get("source_id") != parser.SOURCE_ID:
                raise ValueError("Input must be the municipal inventory")
            db.execute("INSERT INTO acts(id,item) VALUES(?,?)", (item["id"], line))
        if db.execute("SELECT 1 FROM acts LIMIT 1").fetchone() is None:
            raise ValueError("Empty municipal inventory")
        db.execute("INSERT INTO snapshot VALUES(?)", (digest,))


def _audit_saved_pdf_boundaries(db):
    check = "bound-volume-act-extent-and-transcription-v5"
    db.execute("CREATE TABLE IF NOT EXISTS snapshot_checks(name TEXT PRIMARY KEY)")
    if db.execute("SELECT 1 FROM snapshot_checks WHERE name=?", (check,)).fetchone():
        return
    reprocess = []
    for key, item, body in db.execute("SELECT id,item,body FROM acts WHERE status='full_text'"):
        doc = json.loads(zlib.decompress(body))
        if doc["capture"]["media_type"] != "application/pdf":
            continue
        transcription = doc.get("transcription", {})
        if not transcription.get("method") or (transcription["method"] == "embedded_text" and not transcription.get("quality")):
            reprocess.append((key,))
            continue
        try:
            scoped = full_text.isolate_act(doc["text"], json.loads(item), doc.get("original_facsimile"))
        except ValueError:
            scoped = None
        numbers = [full_text.article_number(m) for m in full_text.ARTICLE.finditer(doc["text"])]
        correction = "leia-se como segue" in doc["text"].casefold()
        if correction or scoped != doc["text"].strip() or numbers != [a["number"] for a in doc["articles"]]:
            reprocess.append((key,))
    with db:
        db.executemany("UPDATE acts SET status='pending',body=NULL WHERE id=?", reprocess)
        db.execute("INSERT INTO snapshot_checks VALUES(?)", (check,))


def _write_lines(output, lines):
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, delete=False) as tmp:
        path = Path(tmp.name)
        try:
            for line in lines:
                tmp.write(line + b"\n")
        except BaseException:
            path.unlink(missing_ok=True)
            raise
    path.replace(output)


def acquire(*, inventory, state, output, manifest, workers, fetch=parser._fetch_bytes,
            retry_failed=False, limit=None):
    inventory, state, output = map(Path, (inventory, state, output))
    if not 1 <= workers <= 12:
        raise ValueError("workers must be between 1 and 12")
    if limit is not None and limit <= 0:
        raise ValueError("limit must be positive")
    state.mkdir(parents=True, exist_ok=True)
    captures = full_text.Captures(state / "captures", fetch)
    validator = Draft202012Validator(json.loads(parser.REPO_ROOT.joinpath(
        "overlay/contracts/normalized-document.schema.json").read_text()))

    def download(item):
        doc = full_text.resolve(json.loads(item), manifest, captures)
        validator.validate(doc)
        return zlib.compress(json.dumps(doc, ensure_ascii=False).encode())

    with (state / "refresh.lock").open("a") as lock, closing(sqlite3.connect(state / "state.sqlite")) as db:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db.execute("PRAGMA journal_mode=WAL")
        _initialize(db, inventory)
        _audit_saved_pdf_boundaries(db)
        if retry_failed:
            with db:
                db.execute("UPDATE acts SET status='pending',error=NULL WHERE status='failed'")
        last = db.execute("SELECT MAX(rowid) FROM acts").fetchone()[0]
        lanes = max(1, workers // 2)
        ranges = [(last * i // lanes, last * (i + 1) // lanes + 1) for i in range(lanes)]

        def next_row(slot):
            # The inventory is sorted by act type and date. Work both ends of
            # several ranges so a long historic scan does not stall modern decrees.
            descending = bool(slot % 2)
            order = "DESC" if descending else "ASC"
            for offset in range(lanes):
                lane = (slot // 2 + offset) % lanes
                low, high = ranges[lane]
                if low + 1 >= high:
                    continue
                row = db.execute(
                    "SELECT rowid,id,item FROM acts WHERE rowid>? AND rowid<? AND status='pending' "
                    f"ORDER BY rowid {order} LIMIT 1", (low, high)).fetchone()
                if row:
                    ranges[lane] = (low, row[0]) if descending else (row[0], high)
                    return row
                ranges[lane] = (high, high)
            return None

        submitted = 0
        jobs = {}
        available = list(reversed(range(workers)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            while True:
                size = workers - len(jobs)
                if limit is not None:
                    size = min(size, limit - submitted)
                for _ in range(size):
                    slot = available.pop()
                    row = next_row(slot)
                    if not row:
                        available.append(slot)
                        break
                    _, key, item = row
                    jobs[pool.submit(download, item)] = (key, slot)
                    submitted += 1
                if not jobs:
                    break
                completed, _ = wait(jobs, return_when=FIRST_COMPLETED)
                for job in completed:
                    key, slot = jobs.pop(job)
                    available.append(slot)
                    try:
                        body = job.result()
                    except Exception as exc:
                        with db:
                            db.execute("UPDATE acts SET status='failed',error=? WHERE id=?", (str(exc), key))
                    else:
                        with db:
                            db.execute("UPDATE acts SET status='full_text',body=?,error=NULL WHERE id=?", (body, key))
        report = {"full_text": 0, "failed": 0, "pending": 0}
        report.update(db.execute("SELECT status,COUNT(*) FROM acts GROUP BY status"))
        errors = db.execute("SELECT id,error FROM acts WHERE status='failed' ORDER BY id")
        _write_lines(state / "failures.jsonl", (json.dumps({"id": k, "error": e}).encode() for k, e in errors))
        def verified_lines(rows):
            for (body,) in rows:
                line = zlib.decompress(body)
                doc = json.loads(line)
                sources = [(doc["source_url"], doc["capture"]["sha256"])]
                for field in ("status_evidence", "status_lookup"):
                    if status_source := doc.get(field):
                        sources.append((status_source["source_url"], status_source["sha256"]))
                if receipt := doc.get("original_facsimile"):
                    if "catalogue_url" in receipt:
                        sources.append((receipt["catalogue_url"], receipt["catalogue_sha256"]))
                    if "prefeitura_url" in receipt:
                        sources.append((receipt["prefeitura_url"], receipt["prefeitura_sha256"]))
                for source_url, expected_hash in sources:
                    with gzip.open(captures.path(source_url), "rb") as source:
                        digest = hashlib.file_digest(source, "sha256").hexdigest()
                    if digest != expected_hash:
                        raise ValueError(f"Original capture digest changed for {doc['id']}: {source_url}")
                yield line

        if not report["pending"] and not report["failed"]:
            texts = db.execute("SELECT body FROM acts ORDER BY id")
            _write_lines(output, verified_lines(texts))
        return report


def backup_ledger(state, output):
    source_path = (state / "state.sqlite").resolve(strict=True)
    output = output.absolute()
    if output.resolve() == source_path or (output.exists() and output.samefile(source_path)):
        raise ValueError("Backup destination is the live acquisition ledger")
    if any(Path(str(output) + ext).exists() for ext in ("-wal", "-shm", "-journal")):
        raise ValueError("Backup destination has SQLite sidecars; use a new filename")
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, delete=False) as temp:
        temporary = Path(temp.name)
    try:
        with closing(sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True, timeout=60)) as source:
            source.execute("BEGIN")
            digest, = source.execute("SELECT digest FROM snapshot").fetchone()
            with closing(sqlite3.connect(temporary)) as destination:
                source.backup(destination, pages=512)
                destination.execute("PRAGMA journal_mode=DELETE")
                integrity = destination.execute("PRAGMA integrity_check").fetchall()
                if integrity != [("ok",)]:
                    raise ValueError(f"Backup failed SQLite integrity verification: {integrity[:3]}")
                counts = dict(destination.execute("SELECT status,COUNT(*) FROM acts GROUP BY status"))
                if dict(source.execute("SELECT status,COUNT(*) FROM acts GROUP BY status")) != counts:
                    raise ValueError("Backup row counts differ from the pinned source transaction")
        with temporary.open("rb") as stream:
            os.fsync(stream.fileno())
        os.replace(temporary, output)
        return {"inventory_sha256": digest, "acts": sum(counts.values()), "statuses": counts,
                "integrity_check": "ok", "output": str(output)}
    finally:
        temporary.unlink(missing_ok=True)
        for ext in ("-wal", "-shm", "-journal"):
            Path(str(temporary) + ext).unlink(missing_ok=True)


def main():
    if sys.argv[1:2] == ["backup"]:
        cli = argparse.ArgumentParser(prog=f"{sys.argv[0]} backup",
                                      description="Export a verified, self-contained municipal ledger from its writer environment.")
        cli.add_argument("--state", type=Path, required=True)
        cli.add_argument("--output", type=Path, required=True)
        args = cli.parse_args(sys.argv[2:])
        print(json.dumps(backup_ledger(args.state, args.output), sort_keys=True))
        return 0
    cli = argparse.ArgumentParser(description=__doc__, epilog="Use the backup subcommand to export a live ledger.")
    cli.add_argument("--inventory", required=True, type=Path)
    cli.add_argument("--state", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--workers", type=int, default=4)
    cli.add_argument("--retry-failed", action="store_true")
    cli.add_argument("--limit", type=int)
    args = cli.parse_args()
    report = acquire(**vars(args), manifest=yaml.safe_load(MANIFEST.read_text()))
    print(json.dumps(report, sort_keys=True))
    return int(bool(report["pending"] or report["failed"]))


if __name__ == "__main__":
    sys.exit(main())
