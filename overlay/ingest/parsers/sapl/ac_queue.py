"""Bind Acre's acquisition order to the complete publisher freeze before any download."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

from .inventory import state_tier
from .replay import replay_inventory

FREEZE = Path(__file__).resolve().parents[3] / "inventories/sapl/ac"


def draw():
    report, rows = replay_inventory("ac", FREEZE)
    if report["errors"] or (report["captured_pages"], len(rows)) != (38, 3736):
        raise ValueError("incomplete Acre inventory")
    tier = [item for item in rows if state_tier(item.row) == "A"]
    if len(tier) != 2366:
        raise ValueError("unexpected Tier A denominator")
    seed = sha256((FREEZE / "manifest.json").read_bytes()).hexdigest()

    def rank(item):
        uid = item.row["id"]
        return sha256(f"Q2-AC-v1/{seed}/{uid}".encode("ascii")).digest(), uid

    tier.sort(key=rank)
    queue = [asdict(item) for item in tier]
    encoded = (json.dumps(queue, ensure_ascii=False, sort_keys=True) + "\n").encode()
    binding = dict(manifest_sha256=seed, inventory_count=len(rows), tier_a_count=len(tier),
                   queue_sha256=sha256(encoded).hexdigest(), sample_size=20,
                   method="First 20 ascending SHA256(ASCII Q2-AC-v1/{manifest_sha256}/{decimal_id}), numeric ID tiebreak.",
                   ids=[item.row["id"] for item in tier[:20]])
    return encoded, binding


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args().root
    queue, binding = draw()
    root.mkdir(parents=True, exist_ok=True)
    for name, data in [("queue.json", queue), ("draw.json", (json.dumps(binding, indent=2) + "\n").encode())]:
        path = root / name
        if path.exists() and path.read_bytes() == data:
            continue
        with path.open("xb") as out:
            out.write(data)


if __name__ == "__main__":
    main()
