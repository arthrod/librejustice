"""Bind a state review sample to its complete SAPL inventory before inspecting text."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

from .inventory import state_tier
from .replay import replay_inventory

FREEZE = Path(__file__).resolve().parents[3] / "inventories/sapl/ac"


def draw(uf="ac"):
    pages, population, tier_a = {"ac": (38, 3736, 2366), "al": (41, 4068, 3035), "am": (151, 15044, 11768), "ro": (126, 12506, 8098)}[uf]
    freeze = FREEZE.parent / uf
    report, rows = replay_inventory(uf, freeze)
    if report["errors"] or (report["captured_pages"], len(rows)) != (pages, population):
        raise ValueError(f"incomplete {uf.upper()} inventory")
    tier = [item for item in rows if state_tier(item.row) == "A"]
    if len(tier) != tier_a:
        raise ValueError("unexpected Tier A denominator")
    seed = sha256((freeze / "manifest.json").read_bytes()).hexdigest()

    def rank(item):
        uid = item.row["id"]
        return sha256(f"Q2-{uf.upper()}-v1/{seed}/{uid}".encode("ascii")).digest(), uid

    tier.sort(key=rank)
    queue = [asdict(item) for item in tier]
    encoded = (json.dumps(queue, ensure_ascii=False, sort_keys=True) + "\n").encode()
    binding = dict(manifest_sha256=seed, inventory_count=len(rows), tier_a_count=len(tier),
                   queue_sha256=sha256(encoded).hexdigest(), sample_size=20,
                   method=f"First 20 ascending SHA256(ASCII Q2-{uf.upper()}-v1/{{manifest_sha256}}/{{decimal_id}}), numeric ID tiebreak.",
                   ids=[item.row["id"] for item in tier[:20]])
    return encoded, binding


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--uf", choices=("ac", "al", "am", "ro"), default="ac")
    args = parser.parse_args()
    root = args.root
    queue, binding = draw(args.uf)
    root.mkdir(parents=True, exist_ok=True)
    for name, data in [("queue.json", queue), ("draw.json", (json.dumps(binding, indent=2) + "\n").encode())]:
        path = root / name
        if path.exists() and path.read_bytes() == data:
            continue
        with path.open("xb") as out:
            out.write(data)


if __name__ == "__main__":
    main()
