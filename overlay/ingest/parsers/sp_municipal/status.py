"""Withdraw unsupported force claims and enrich previously acquired acts from Prefeitura detail pages."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import zlib

from overlay.ingest.parsers.sp_municipal import full_text, parser


def batches(db, act_id=None):
    last = 0
    while True:
        rows = db.execute(
            "SELECT rowid,id,item,body FROM acts WHERE rowid>? AND status='full_text' "
            "AND (? IS NULL OR id=?) ORDER BY rowid LIMIT 48", (last, act_id, act_id)).fetchall()
        if not rows:
            return
        last = rows[-1][0]
        yield rows


def store(db, key, previous, doc):
    body = zlib.compress(json.dumps(doc, ensure_ascii=False).encode())
    return db.execute("UPDATE acts SET body=? WHERE status='full_text' AND id=? AND body=?",
                      (body, key, previous)).rowcount


def refresh(ledger, captures, workers=4, act_id=None):
    counts = {"unsupported_withdrawn": 0, "checked": 0, "failed": 0}
    with closing(sqlite3.connect(ledger, timeout=30)) as db:
        if act_id and not db.execute("SELECT 1 FROM acts WHERE id=? AND status='full_text'", (act_id,)).fetchone():
            raise ValueError(f"No acquired full text for {act_id}")
        # Withdraw stale affirmative labels before performing network lookups.
        for batch in batches(db, act_id):
            with db:
                for _, key, _, body in batch:
                    doc = json.loads(zlib.decompress(body))
                    if doc.get("status") == "in_force" and not doc.get("status_evidence"):
                        counts["unsupported_withdrawn"] += store(db, key, body, {**doc, "status": "unknown"})
        def lookup(record):
            _, key, item, body = record
            doc = json.loads(zlib.decompress(body))
            if doc.get("status_evidence") or doc.get("status_lookup"):
                return None
            try:
                return key, body, full_text.publisher_status(doc, json.loads(item), captures)
            except (OSError, ValueError, parser.IncompleteInventoryError) as exc:
                print(f"{key}: {exc}", flush=True)
                return key, body, None
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for batch in batches(db, act_id):
                results = list(pool.map(lookup, batch))
                with db:
                    for result in results:
                        if result:
                            key, previous, doc = result
                            if doc is None:
                                counts["failed"] += 1
                            else:
                                counts["checked"] += store(db, key, previous, doc)
    return counts


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ledger", type=Path, required=True)
    cli.add_argument("--state", type=Path, required=True)
    cli.add_argument("--act", help="Refresh a single normalized act identifier")
    cli.add_argument("--workers", type=int, default=4)
    args = cli.parse_args()
    if args.workers < 1 or not args.ledger.is_file():
        cli.error("Expected an existing acquisition ledger and positive worker count")
    captures = full_text.Captures(args.state / "captures", parser._fetch_bytes)
    report = refresh(args.ledger, captures, args.workers, args.act)
    print(json.dumps(report))
    return int(bool(report["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
