"""Draw and measure independent per-publisher Q1 cohorts from offline inventories."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from importlib import import_module
import json
from pathlib import Path
from tempfile import TemporaryDirectory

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
    stratum_statuses = defaultdict(Counter)
    for key, tier, decade, kind in sample(rows, 400, seed):
        doc = baseline.get(key)
        historical = None
        gap = content_gap(doc) if doc is not None else "absent_baseline_record"
        if not gap:
            historical = {
                "date": doc["date"], "source_url": doc["source_url"],
                "retrieved_at": doc.get("fetched_at") or doc["capture"].get("retrieved_at"),
                "body_sha256": doc["capture"]["sha256"],
                "normalized_sha256": digest(normalized(doc["text"]).encode()),
            }
        fresh = None
        observation = "no_observation_archive" if archive is None else "no_verified_observation"
        rejection = None
        if archive is not None and doc:
            from overlay.ci.q1_observation import verify
            try:
                fresh = verify(source, key, doc, archive, since, until)
            except ValueError as exc:
                observation, rejection = "rejected", str(exc)
            if fresh:
                observation = "verified"
        if historical and fresh:
            status = "match" if historical["normalized_sha256"] == fresh["normalized_sha256"] else "mismatch"
        elif historical:
            status = "missing_fresh_text"
        elif fresh:
            status = "missing_historical_text"
        else:
            status = "both_missing"
        selected.append(dict(source=source, id=key, tier=tier, decade=decade, kind=kind,
                             historical_record_present=doc is not None, historical_gap=gap,
                             historical=historical, fresh=fresh, observation=observation,
                             rejection=rejection, status=status))
        stratum_statuses[tier, decade, kind][status] += 1
        statuses[tier][status] += 1
    tiers = {}
    for tier in TIERS:
        counts = statuses[tier]
        compared = counts["match"] + counts["mismatch"]
        tiers[tier] = dict(population=sum(n for (t, _, _), n in population.items() if t == tier),
                           selected=sum(counts.values()), statuses=dict(counts), compared=compared,
                           with_historical_text=compared + counts["missing_fresh_text"],
                           with_fresh_text=compared + counts["missing_historical_text"],
                           mismatch_fraction_of_compared=counts["mismatch"] / compared if compared else None)
    strata = [
        dict(tier=t, decade=d, kind=k, population=population[t, d, k],
             selected=sum(stratum_statuses[t, d, k].values()), statuses=dict(stratum_statuses[t, d, k]))
        for t in TIERS for d in sorted({r[2] for r in rows}) for k in sorted({r[3] for r in rows})
    ]
    return dict(tiers=tiers, strata=strata,
                draw_sha256=digest(b"".join(json_line([r[k] for k in ("id", "tier", "decade", "kind")])
                                            for r in selected)),
                frame_sha256=digest(b"".join(map(json_line, sorted(rows))))), selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=ROOTS)
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--pr-ledger-sha256", help="independent pin for another Paraná annual receipt ledger")
    parser.add_argument("--output", type=Path, required=True, help="new directory for this receipt")
    parser.add_argument("--seed", default=DEFAULT_SEED)
    parser.add_argument("--federal-snapshot", type=Path, help="pinned pilot federal.jsonl")
    parser.add_argument("--observations", type=Path, help="independently collected HTTP archive")
    parser.add_argument("--since", type=datetime.fromisoformat)
    parser.add_argument("--until", type=datetime.fromisoformat)
    args = parser.parse_args()
    if args.pr_ledger_sha256 and args.source != "pr":
        parser.error("--pr-ledger-sha256 requires Paraná")
    if args.federal_snapshot and args.source != "federal":
        parser.error("--federal-snapshot requires the federal source")
    if args.output.exists():
        parser.error("output already exists")
    if args.observations or args.since or args.until:
        if (not args.observations or not args.observations.is_dir()
                or not args.since or not args.until or not args.since.tzinfo or not args.until.tzinfo
                or args.since >= args.until):
            parser.error("observations require an archive and a dated, timezone-aware window")
    from overlay.ci import q1_baseline
    root = args.inventory or ROOTS[args.source]
    adapter = import_module(f"overlay.ci.q1_{args.source}")
    options = {"ledger_sha256": args.pr_ledger_sha256} if args.pr_ledger_sha256 else {}
    scope, rows = adapter.load(root, **options)
    baseline = q1_baseline.load(args.source, root, args.federal_snapshot, **options)
    report, selected = measure(args.source, rows, baseline, args.seed,
                               archive=args.observations, since=args.since, until=args.until)
    data = b"".join(map(json_line, selected))
    if args.source == "federal":
        federal_root = OVERLAY / "inventories/federal"
        historical_inputs = ["senate/acquisition-summary.json", "senate/acquisition-captures.zip"]
        if args.federal_snapshot:
            historical_inputs.extend(["pilot/summary.json", "pilot/ledger.jsonl"])
        report["historical_input_sha256"] = {
            name: digest((federal_root / name).read_bytes()) for name in historical_inputs
        }
    else:
        manifest = OVERLAY / f"manifests/{args.source}_estadual.yaml"
        report["historical_input_sha256"] = {manifest.name: digest(manifest.read_bytes())}
    report.update(source=args.source, inventory_scope=scope, seed=args.seed, size_per_tier=400,
                  algorithm="alesp_sample.sample", schema_version=1,
                  sample_sha256=digest(data), inventory_count=len(rows),
                  historical_baseline=("pinned federal pilot" if args.federal_snapshot else
                                       "pinned federal acquisition ledger" if args.source == "federal" else
                                       "repository frozen publisher replay"),
                  observations_supplied=bool(args.observations),
                  since=args.since.isoformat() if args.since else None,
                  until=args.until.isoformat() if args.until else None)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as staging:
        receipt = Path(staging) / "receipt"
        receipt.mkdir()
        (receipt / "sample.jsonl").write_bytes(data)
        (receipt / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        receipt.rename(args.output)


if __name__ == "__main__":
    main()
