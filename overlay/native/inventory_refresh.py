"""Daily official inventory snapshots for the native supercronic service."""
import argparse
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import fcntl
import json
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError

from overlay.ingest.parsers.federal.senate_inventory import (
    BASE, atomic, capture, encoded, listing, preserve,
)
from overlay.ingest.parsers.federal.senate_transport import SenateClient
from overlay.ingest.parsers.sp_estadual.acquire import atomic_gzip
from overlay.ingest.parsers.sp_estadual.freeze import summarize


class AlespClient(SenateClient):
    origin = "https://www3.al.sp.gov.br"
    minimum_interval = 2.0


ALESP = AlespClient.origin + "/repositorio/dados-abertos/output/xml/normas.xml"
CLIENTS = {"federal": SenateClient, "sp_estadual": AlespClient}


def collect(folder, source, day, fetch):
    if source == "sp_estadual":
        raw = fetch(ALESP)
        summary = summarize(raw)
        atomic_gzip(folder / "normas.xml.gz", raw)
        return summary

    # Recheck the prior signing year across the 48-hour New Year window.
    years = sorted({day.year, (day - timedelta(days=2)).year})
    summaries = {}
    for year in years:
        key = str(year)
        raw, ref = capture(folder, key, f"{BASE}/lista?ano={year}", fetch)
        rows, duplicates = listing(raw, year)
        preserve(folder, key, raw, ref)
        atomic(folder / f"{year}.jsonl", b"".join(encoded(row) for row in rows.values()))
        summaries[key] = {**ref, "inventory_count": len(rows), "duplicates": sum(duplicates.values())}
    return {"years": summaries}


def run(root, source, day, client):
    publisher = root / source
    folder = publisher / day.isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    with (publisher / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        marker = folder / "inventory.json"
        if marker.exists():
            return 0
        cooldown = publisher / "retry-after"
        try:
            if cooldown.exists() and time.time() < float(cooldown.read_text()):
                raise RuntimeError("publisher Retry-After remains in effect")
            inventory = collect(folder, source, day, client())
            atomic(marker, encoded(inventory))
            event = {"status": "complete"}
        except Exception as exc:
            event = {"status": "failed", "error": str(exc)}
            if isinstance(exc, HTTPError) and exc.headers:
                retry = exc.headers.get("Retry-After", "").strip()
                if retry:
                    try:
                        deadline = (time.time() + int(retry) if retry.isdigit()
                                    else parsedate_to_datetime(retry).timestamp())
                    except (OverflowError, TypeError, ValueError):
                        deadline = time.time() + 86400
                    atomic(cooldown, str(deadline).encode())
        event.update(source=source, day=str(day), observed_at=datetime.now(timezone.utc).isoformat())
        with (folder / "attempts.jsonl").open("ab") as log:
            log.write(encoded(event))
        failed = event["status"] == "failed"
        print(json.dumps(event), file=sys.stderr if failed else sys.stdout, flush=True)
        return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=CLIENTS)
    args = parser.parse_args()
    root = Path(os.environ.get("LIBREJUSTICE_STATE_DIR", "/var/lib/librejustice")) / "ingest/official-inventory"
    return run(root, args.source, datetime.now(timezone.utc).date(),
               lambda: CLIENTS[args.source](os.environ.get("JL_PUBLISHER_CONTACT", "")))


if __name__ == "__main__":
    sys.exit(main())
