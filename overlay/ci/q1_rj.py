"""Replay the frozen ALERJ ordinary-law index and its publisher-linked continuation."""
import hashlib
import json
from pathlib import Path

from overlay.ingest.parsers.rj_estadual.pagination import enumerate_pages


def load(root: Path):
    summary_bytes = (root / "summary.json").read_bytes()
    summary = json.loads(summary_bytes)
    receipts = {int(p.stem) for p in (root / "receipts").glob("*.json")}
    replay = enumerate_pages(root, limit=len(receipts))
    if set(replay["pages"]) != receipts:
        raise ValueError("unreachable ALERJ page receipt")
    fields = ("complete", "next_start", "pages", "count", "overlapping_rows", "counts_by_year")
    for field in fields:
        if replay[field] != summary[field]:
            raise ValueError(f"ALERJ {field} disagrees with replay")
    pages = {}
    for start in replay["pages"]:
        receipt = json.loads((root / "receipts" / f"{start}.json").read_bytes())
        pages[str(start)] = receipt["sha256"]
    scope = {field: replay[field] for field in fields}
    scope.update(scope="Captured ALERJ ordinary-law index pages in ascending publisher order.",
                 inventory_count=replay["count"], page_sha256=pages,
                 summary_sha256=hashlib.sha256(summary_bytes).hexdigest())
    rows = [(f"rj_estadual:{aid}", "A", (row["year"] or 0) // 10 * 10, "lei")
            for aid, row in sorted(replay["records"].items())]
    return scope, rows
