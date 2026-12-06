"""Run inside the sealed benchmark network, one fresh client per measurement."""

import json
import os
import re
import resource
import subprocess
import sys
import time
from pathlib import Path

import psycopg

phase = sys.argv[1]
url = os.environ["LIBREJUSTICE_DB_URL"]
if not re.fullmatch(
    r"postgresql://postgres@lj-x7-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}-db/postgres",
    url,
):
    sys.exit("Run native/run.sh to create a private Wave 1 database")
relations = [
    "legal_text",
    "legal_article",
    "legal_toc_edge",
    "legal_article_passage",
    "text_publication",
    "jl_native_observation",
    "jl_native_applied",
    "jl_native_handoff",
]
with psycopg.connect(url, autocommit=True) as db:

    def stats():
        sizes = {}
        indexes = {}
        for table in relations:
            if not db.execute("SELECT to_regclass(%s)", (table,)).fetchone()[0]:
                continue
            count, table_bytes, index_bytes = db.execute(
                f"SELECT count(*),pg_table_size('{table}'),pg_indexes_size('{table}') FROM {table}"
            ).fetchone()
            sizes[table] = {
                "rows": count,
                "table_bytes": table_bytes,
                "index_bytes": index_bytes,
            }
            for name, size in db.execute(
                "SELECT indexrelid::regclass::text, pg_relation_size(indexrelid) FROM pg_index "
                "WHERE indrelid=to_regclass(%s)",
                (table,),
            ):
                indexes[name] = size
        db_peak = db.execute(
            "SELECT pg_read_file('/sys/fs/cgroup/memory.peak', 0, 80)"
        ).fetchone()[0]
        return {
            "relations": sizes,
            "indexes": indexes,
            "db_cgroup_peak_bytes": int(db_peak),
            "database_bytes": db.execute(
                "SELECT pg_database_size(current_database())"
            ).fetchone()[0],
        }

    before = stats()
    start_lsn = db.execute("SELECT pg_current_wal_insert_lsn()").fetchone()[0]
    start = time.monotonic()
    proc = subprocess.run(
        [sys.executable, "-m", "overlay.native.sync"],
        check=False,
        capture_output=True,
        text=True,
    )
    elapsed = time.monotonic() - start
    if proc.returncode:
        sys.exit(proc.stderr + proc.stdout)
    expected = {"baseline": 69, "refresh": 16, "unchanged": 0}[phase]
    if f"Native handoff applied {expected} documents" not in proc.stdout.splitlines():
        sys.exit(proc.stdout)
    wal = db.execute(
        "SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(), %s)", (start_lsn,)
    ).fetchone()[0]
    after = stats()
    if after["relations"]["legal_text"]["rows"] != (69 if phase == "baseline" else 85):
        raise RuntimeError("unexpected native text count")
    print(
        json.dumps(
            {
                "phase": phase,
                "applied": expected,
                "seconds": elapsed,
                "client_maxrss_bytes": resource.getrusage(
                    resource.RUSAGE_CHILDREN
                ).ru_maxrss
                * 1024,
                "client_cgroup_peak_bytes": int(
                    Path("/sys/fs/cgroup/memory.peak").read_text()
                ),
                "wal_bytes": int(wal),
                "before": before,
                "after": after,
            }
        )
    )
