"""Draw candidates from captured Paraná ordinary-law annual list pages."""
import hashlib
import json
from pathlib import Path

import yaml

from overlay.ingest.core.runner import REPO_ROOT
from overlay.ingest.parsers.pr_estadual.catalog import law_identity, read_annual_catalog


def load(root: Path):
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/pr_estadual.yaml").read_bytes())
    query = manifest["index_count_query"]
    ledger_bytes = (root / Path(query["receipt_path"]).name).read_bytes()
    digest = hashlib.sha256(ledger_bytes).hexdigest()
    if digest != query["receipt_sha256"]:
        raise ValueError("Paraná annual receipt ledger digest mismatch")
    ledger = json.loads(ledger_bytes)
    archive = root / Path(manifest["url"]).name
    records, conflicts = read_annual_catalog(archive, ledger)
    counts = {year: page["count"] for year, page in ledger["years"].items()}
    if sum(counts.values()) != ledger["count"]:
        raise ValueError("Paraná annual listing total disagrees with receipt ledger")
    years = set(map(int, counts))
    rows = []
    undated = []
    for aid, (row, _) in sorted(records.items()):
        decade = 0
        if aid not in conflicts:
            try:
                date, _ = law_identity(row["title"])
                decade = date.year // 10 * 10
            except ValueError:
                undated.append(aid)
        rows.append((f"pr_estadual:{aid}", "A", decade, "lei"))
    return {
        "scope": ledger["scope"], "complete": False, "inventory_count": len(rows),
        "counts_by_listing_year": counts, "ledger_sha256": digest,
        "absent_years_between_captures": sorted(set(range(min(years), max(years) + 1)) - years),
        "conflicting_ids": sorted(conflicts), "unrecognized_headings": undated,
    }, rows
