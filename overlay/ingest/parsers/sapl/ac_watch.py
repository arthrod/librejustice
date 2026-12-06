"""Checkpoint offline coverage alongside an existing, independently managed Acre worker."""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from .inventory import save


def running(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def snapshot(root):
    # Each checkpoint uses the currently checked-out offline classifier.
    subprocess.run([sys.executable, "-m", "overlay.ingest.parsers.sapl.ac_progress", str(root)], check=True)
    return json.loads((root / "progress.json").read_bytes())


def watch(root, pid, *, replay=snapshot, sleep=time.sleep, alive=running):
    draw = json.loads((root / "draw.json").read_bytes())
    q2 = {f"{uid}.json" for uid in draw["ids"]}
    total = draw["tier_a_count"]
    last_batch = -1
    q2_reported = False
    while True:
        active = alive(pid)
        receipts = {p.name for p in (root / "receipts").glob("*.json")}
        count = len(receipts)
        if count > total:
            raise ValueError("more Acre receipts than official Tier A rows")
        terminal = None
        if (root.parent / "host/DENIED.json").exists() or (root / "DENIED.json").exists():
            terminal = "publisher_stop"
        elif count == total:
            terminal = "complete"
        elif not active:
            terminal = "worker_exited"
        q2_ready = q2 <= receipts
        if terminal or (q2_ready and not q2_reported) or count // 100 > last_batch:
            reason = terminal or ("q2" if q2_ready and not q2_reported else "progress")
            report = replay(root)
            observed = total - report["acquisition"].get("pending", 0)
            if terminal == "complete" and observed != total:
                raise ValueError("Acre receipts do not cover the official queue")
            now = datetime.now(timezone.utc)
            checkpoint = dict(reason=reason, worker_pid=pid, observed=observed,
                              at=now.isoformat(), report=report)
            save(root / "checkpoints" / (now.strftime("%Y%m%dT%H%M%S.%fZ") + ".json"), checkpoint)
            print(f"{checkpoint['at']} {reason} {observed}/{total}", flush=True)
            q2_reported = q2_ready
            last_batch = count // 100
        if terminal:
            return terminal
        sleep(15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--pid", required=True, type=int, help="PID of the existing bounded worker")
    args = parser.parse_args()
    if args.pid < 1:
        parser.error("PID must be positive")
    with (args.root / "watch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        reason = watch(args.root, args.pid)
    return 0 if reason == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
