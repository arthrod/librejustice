"""Replay the frozen Senado Federal annual-list sample for Q1."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from overlay.ingest.parsers.federal.senate_inventory import BASE, listing


def load(root: Path, *, acts_by_id=None):
    """Verify annual list bytes, membership and classifications against the receipt."""
    summary_bytes = (root / "summary.json").read_bytes()
    summary = json.loads(summary_bytes)
    if summary.get("source") != "Senado Federal" or summary.get("coverage") != "annual_list_sample":
        raise ValueError("expected Senado Federal annual-list sample receipt")
    years = summary["years"]
    if not years or any(len(year) != 4 or not year.isdecimal() for year in years):
        raise ValueError("invalid Senate annual-list years")

    rows = []
    seen = set()
    observed = {}
    raw_total = 0
    with ZipFile(root / "annual-lists.zip") as archive:
        if sorted(archive.namelist()) != sorted(f"{year}.json" for year in years):
            raise ValueError("Senate annual-list archive members differ from receipt")
        for year, receipt in sorted(years.items()):
            data = archive.read(f"{year}.json")
            digest = sha256(data).hexdigest()
            if digest != receipt["sha256"]:
                raise ValueError(f"Senate {year} annual-list SHA-256 mismatch")
            acts, duplicates = listing(data, int(year))
            raw_count = len(acts) + sum(duplicates.values())
            checks = {
                "url": f"{BASE}/lista?ano={year}",
                "count": len(acts),
                "raw_rows": raw_count,
                "duplicate_rows_by_id": dict(duplicates),
                "by_tier": dict(Counter(act["tier"] for act in acts.values())),
                "by_type": dict(Counter(act["type"] for act in acts.values())),
                "publisher_version": json.loads(data)["ListaDocumento"]["Metadados"]["Versao"],
            }
            for key, actual in checks.items():
                if actual != receipt[key]:
                    raise ValueError(f"Senate {year} annual-list {key} mismatch")
            if seen.intersection(acts):
                raise ValueError(f"Senate {year} repeats an ID from another annual list")
            seen.update(acts)
            raw_total += raw_count
            observed[year] = {**checks, "sha256": digest}
            for uid, act in acts.items():
                key = f"federal_senate:{uid}"
                if acts_by_id is not None:
                    acts_by_id[key] = act
                rows.append((key, act["tier"], int(year) // 10 * 10, act["type"]))
    if len(rows) != summary["distinct_acts"] or raw_total != summary["raw_rows"]:
        raise ValueError("Senate annual-list aggregate count mismatch")
    scope = {
        "source": "Senado Federal",
        "coverage": "annual_list_sample",
        "summary_sha256": sha256(summary_bytes).hexdigest(),
        "years": observed,
        "distinct_acts": len(rows),
        "raw_rows": raw_total,
    }
    return scope, rows
