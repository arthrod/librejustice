"""Measure São Paulo text availability against the frozen publisher inventory."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from overlay.ci.alesp_sample import inventory_rows
from overlay.ci.full_content import STATE_INVENTORY, content_gap


def reconcile(inventory, docs):
    unseen = set(inventory)
    totals = Counter(inventory.values())
    result = {tier: dict(inventory=n, full_text=0, metadata_only=0, failed=0, reasons=Counter())
              for tier, n in totals.items()}
    for doc in docs:
        key = str(doc.get("id_norma", ""))
        if key not in unseen:
            raise ValueError(f"Unknown or duplicate official ALESP identifier {key!r}")
        unseen.remove(key)
        row = result[inventory[key]]
        reason = content_gap(doc)
        if reason is None:
            row["full_text"] += 1
        elif reason == "metadata_only":
            row["metadata_only"] += 1
            row["reasons"][doc.get("acquisition_status") or "unspecified"] += 1
        else:
            row["failed"] += 1
            row["reasons"][reason] += 1
    for key in unseen:
        row = result[inventory[key]]
        row["failed"] += 1
        row["reasons"]["missing_publisher_act"] += 1
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    args = parser.parse_args()
    summary, rows = inventory_rows(STATE_INVENTORY)
    inventory = {key: tier for key, tier, _, _ in rows}
    if len(inventory) != summary["inventory_count"]:
        raise ValueError("Publisher count mismatch")
    checksum = hashlib.sha256()
    with args.store.open("rb") as stream:
        def records():
            for line in stream:
                checksum.update(line)
                yield json.loads(line)
        tiers = reconcile(inventory, records())
    print(json.dumps(dict(inventory_sha256=summary["sha256"], store_sha256=checksum.hexdigest(),
                          tiers=tiers), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
