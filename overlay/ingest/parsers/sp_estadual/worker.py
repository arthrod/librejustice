"""Bind a shared worker ledger to its persistent source archive before startup."""
import fcntl
import os
import sqlite3
from pathlib import Path
import sys
import tempfile
import uuid


def write_marker(path, token):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        out.write(token.encode())
        out.flush()
        os.fsync(out.fileno())
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink()


def bind(archive, ledger):
    archive_marker = archive / ".alesp-archive-id"
    ledger_marker = ledger / ".alesp-archive-id"
    with (ledger / ".alesp-bind.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if ledger_marker.exists():
            if not archive_marker.exists() or archive_marker.read_bytes() != ledger_marker.read_bytes():
                raise ValueError("The acquisition ledger belongs to another source archive")
            return
        # Existing ledgers predate the marker. A matching sample
        # of their own content-addressed originals must exist in the archive.
        database = ledger / "acquisition.sqlite"
        if database.is_file():
            with sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True, timeout=60) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='acts'").fetchone():
                    for sha, in db.execute("SELECT sha FROM acts WHERE state='captured' AND sha IS NOT NULL LIMIT 40"):
                        if not (archive / "blobs" / sha[:2] / (sha + ".gz")).is_file():
                            raise ValueError("Existing acquisition ledger lacks matching archived originals")
        if not archive_marker.exists():
            write_marker(archive_marker, str(uuid.uuid4()))
        token = str(uuid.UUID(archive_marker.read_text()))
        write_marker(ledger_marker, token)


if __name__ == "__main__":
    bind(Path("/data"), Path("/ledger"))
    os.execvp(sys.argv[1], sys.argv[1:])
