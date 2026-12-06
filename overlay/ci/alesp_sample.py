"""Draw the Q1 sample from a verified frozen ALESP inventory."""
import argparse
from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from overlay.ingest.parsers.sp_estadual.alesp import _parse_xml_date
from overlay.ingest.parsers.sp_estadual.freeze import classify_tier
from overlay.ci.full_content import STATE_INVENTORY


def sample(rows, size, seed):
    """Guarantee stratum representation, then allocate by population per seat."""
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        identifier, tier, decade, kind = row
        rank = hashlib.sha256(f"{seed}/{identifier}".encode()).digest()
        groups[tier][decade, kind].append((rank, row))
    selected = []
    for tier, strata in sorted(groups.items()):
        if len(strata) > size:
            raise ValueError(f"Sample size too small for {tier} strata")
        allocation = dict.fromkeys(strata, 1)
        remaining = min(size, sum(map(len, strata.values()))) - len(strata)
        for _ in range(remaining):
            eligible = (key for key in strata if allocation[key] < len(strata[key]))
            key = max(eligible, key=lambda k: (len(strata[k]) / (allocation[k] + 1), k))
            allocation[key] += 1
        for key in sorted(strata):
            selected.extend(row for _, row in sorted(strata[key])[:allocation[key]])
    return selected


def inventory_rows(directory):
    summary = json.loads((directory / "summary.json").read_text())
    with gzip.open(directory / "normas.xml.gz", "rb") as capture:
        if hashlib.file_digest(capture, "sha256").hexdigest() != summary["sha256"]:
            raise ValueError("Frozen inventory hash mismatch")
        capture.seek(0)
        rows = []
        for _, row in ET.iterparse(capture):
            if row.tag == "norma":
                date = _parse_xml_date(row.findtext("data"))
                decade = int(date[:4]) // 10 * 10 if date else 0
                kind = (row.findtext("idTipo") or "").strip()
                tier = classify_tier(kind, row.findtext("numero"))
                rows.append((row.findtext("idNorma"), tier, decade, kind))
                row.clear()
    return summary, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, default=STATE_INVENTORY)
    args = parser.parse_args()
    summary, rows = inventory_rows(args.inventory)
    for identifier, tier, decade, kind in sample(rows, 400, summary["sha256"]):
        print(json.dumps(dict(id_norma=identifier, tier=tier, decade=decade, id_tipo=kind)))


if __name__ == "__main__":
    main()
