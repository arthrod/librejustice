"""Draw and measure independent per-publisher Q1 cohorts from offline inventories."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from importlib import import_module
import json
from pathlib import Path

from overlay.ci.alesp_sample import sample
from overlay.ci.full_content import content_gap
from overlay.ci.q1_audit import digest, normalized

OVERLAY = Path(__file__).resolve().parents[1]
ROOTS = {
    "federal": OVERLAY / "inventories/federal/senate",
    "ac": OVERLAY / "inventories/sapl/ac",
    "rj": OVERLAY / "inventories/rj_estadual/ordinary-index",
    "pr": OVERLAY / "fixtures/raw/pr_estadual",
}
TIERS = ("A", "B", "C")
DEFAULT_SEED = "librejustice-q1-651-v1"


def json_line(row):
    return (json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def measure(source, rows, baseline, seed, *, archive=None, since=None, until=None):
    if len({row[0] for row in rows}) != len(rows):
        raise ValueError("duplicate source-qualified inventory identity")
    if any(tier not in TIERS for _, tier, _, _ in rows):
        raise ValueError("unknown inventory tier")
    population = Counter(row[1:] for row in rows)
    selected = []
    statuses = defaultdict(Counter)
    allocation = Counter()
    for key, tier, decade, kind in sample(rows, 400, seed):
        doc = baseline.get(key)
        historical = None
        if doc is not None and not content_gap(doc):
            historical = {
                "date": doc["date"], "source_url": doc["source_url"],
                "retrieved_at": doc["fetched_at"], "body_sha256": doc["capture"]["sha256"],
                "normalized_sha256": digest(normalized(doc["text"]).encode()),
            }
        fresh = None
        if archive is not None and source in {"rj", "pr"} and doc:
            from overlay.ci.q1_observation import verify
            fresh = verify(source, key, doc, archive, since, until)
        if historical and fresh:
            status = "match" if historical["normalized_sha256"] == fresh["normalized_sha256"] else "mismatch"
        elif historical:
            status = "missing_fresh_text"
        elif fresh:
            status = "missing_historical_text"
        else:
            status = "both_missing"
        selected.append(dict(source=source, id=key, tier=tier, decade=decade, kind=kind,
                             historical_record_present=doc is not None,
                             historical=historical, fresh=fresh, status=status))
        allocation[tier, decade, kind] += 1
        statuses[tier][status] += 1
    tiers = {}
    for tier in TIERS:
        counts = statuses[tier]
        compared = counts["match"] + counts["mismatch"]
        tiers[tier] = dict(population=sum(n for (t, _, _), n in population.items() if t == tier),
                           selected=sum(counts.values()), statuses=dict(counts), compared=compared,
                           mismatch_fraction_of_compared=counts["mismatch"] / compared if compared else None)
    strata = [
        dict(tier=t, decade=d, kind=k, population=population[t, d, k], selected=allocation[t, d, k])
        for t in TIERS for d in sorted({r[2] for r in rows}) for k in sorted({r[3] for r in rows})
    ]
    return dict(tiers=tiers, strata=strata,
                frame_sha256=digest(b"".join(map(json_line, sorted(rows))))), selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=ROOTS)
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--output", type=Path, required=True, help="new directory for this receipt")
    parser.add_argument("--seed", default=DEFAULT_SEED)
    parser.add_argument("--federal-snapshot", type=Path, help="pinned pilot federal.jsonl")
    parser.add_argument("--observations", type=Path, help="independently collected RJ/PR HTTP archive")
    parser.add_argument("--since", type=datetime.fromisoformat)
    parser.add_argument("--until", type=datetime.fromisoformat)
    args = parser.parse_args()
    if args.observations or args.since or args.until:
        if (args.source not in {"rj", "pr"} or not args.observations or not args.observations.is_dir()
                or not args.since or not args.until or not args.since.tzinfo or not args.until.tzinfo
                or args.since >= args.until):
            parser.error("observations require an RJ/PR archive and a dated, timezone-aware window")
    from overlay.ci import q1_baseline
    root = args.inventory or ROOTS[args.source]
    scope, rows = import_module(f"overlay.ci.q1_{args.source}").load(root)
    baseline = q1_baseline.load(args.source, root, args.federal_snapshot)
    report, selected = measure(args.source, rows, baseline, args.seed,
                               archive=args.observations, since=args.since, until=args.until)
    data = b"".join(map(json_line, selected))
    report.update(source=args.source, inventory_scope=scope, seed=args.seed, size_per_tier=400,
                  algorithm="alesp_sample.sample", schema_version=1,
                  sample_sha256=digest(data), inventory_count=len(rows),
                  historical_baseline=("pinned federal pilot" if args.federal_snapshot else
                                       "no federal snapshot" if args.source == "federal" else
                                       "repository frozen publisher replay"),
                  observations_supplied=bool(args.observations),
                  since=args.since.isoformat() if args.since else None,
                  until=args.until.isoformat() if args.until else None)
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "sample.jsonl").write_bytes(data)
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
