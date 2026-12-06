"""Compare the F4 frozen primary candidates with archived publication evidence offline."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from .audit_attachments import audit_attachments
from .audit_inputs import PILOT, load_sample, read_capture
from .truncation_body import compare_body


def compare_edition(raw, candidate, annex_root):
    return {
        "body": compare_body(raw, candidate),
        "attachments": audit_attachments(raw, candidate, source_url=candidate["source_url"],
                                         annex_root=annex_root),
    }


def alternate_candidates(replay, pins, sample):
    wanted = {(ledger["id"], e["source_url"]) for _, ledger in sample
              for e in ledger["editions"] if not e["primary"]}
    raw = (replay / "editions.jsonl").read_bytes()
    if sha256(raw).hexdigest() != pins["editions.jsonl"]:
        raise ValueError("Frozen edition candidates digest mismatch")
    editions = {}
    for candidate in map(json.loads, raw.splitlines()):
        key = candidate["id"], candidate["source_url"]
        if key in wanted:
            editions[key] = candidate
    if editions.keys() != wanted:
        raise ValueError("Missing candidate edition")
    return editions


def inspect_act(candidate, ledger, archive, annex_root, alternates):
    primary, = (e for e in ledger["editions"] if e["primary"])
    row = {key: candidate[key] for key in ("id", "date", "doc_type", "availability")}
    row["primary_role"] = primary["role"]
    row["editions"] = []
    for edition in ledger["editions"]:
        evidence = {key: edition[key] for key in ("source_url", "role", "sha256", "capture", "primary")}
        row["editions"].append(evidence)
        try:
            raw = read_capture(edition, archive)
        except FileNotFoundError:
            evidence["capture_status"] = "missing"
            continue
        except ValueError as error:
            evidence.update(capture_status="unreviewable", error=str(error))
            continue
        evidence["capture_status"] = "verified"
        if edition["primary"]:
            row.update(compare_edition(raw, candidate, annex_root))
        else:
            alternate = alternates[(candidate["id"], edition["source_url"])]
            evidence["edition_comparison"] = compare_edition(raw, alternate, annex_root)
    row["uncaptured_publications"] = ledger["replay"]["uncaptured_publications"]
    comparable = primary["role"] == "original"
    if not comparable:
        originals = [e for e in row["editions"] if e["role"] == "original"]
        row["original_comparison"] = "missing_original"
        if any(e["capture_status"] == "verified" for e in originals):
            row["original_comparison"] = "different_edition"
        elif originals:
            row["original_comparison"] = originals[0]["capture_status"]
    else:
        row["original_comparison"] = next(e["capture_status"] for e in row["editions"] if e["primary"])

    body = row.get("body", {}).get("status")
    attachments = row.get("attachments", {}).get("status")
    if row["original_comparison"] != "verified":
        row["assessment"] = row["original_comparison"]
    elif attachments == "defect":
        row["assessment"] = "incomplete_attachment"
    elif body == "mismatch" and all(f.get("category") == "index_overcount"
                                    for f in row["body"]["findings"]):
        row["assessment"] = "index_overcount"
    elif body == "mismatch":
        row["assessment"] = "discrepancy"
    elif body == "matched" and attachments == "reviewed":
        row["assessment"] = "matched"
    else:
        row["assessment"] = "unreviewable"
    return row


def tally(rows):
    breakdown = {}
    for row in rows:
        breakdown.setdefault(row["availability"], Counter())[row["assessment"]] += 1
    full = breakdown.get("full_text", {})
    return {
        "sample": len(rows), "population": 790, "by_availability": breakdown,
        "types": Counter(row["doc_type"] for row in rows),
        "date_range": [min(row["date"] for row in rows), max(row["date"] for row in rows)],
        "zero_false_full_established": len(rows) == 400 and sum(full.values()) > 0
        and sum(full.values()) == full.get("matched", 0),
    }


def audit(replay, pins, args):
    sample = load_sample(replay, pins=pins)
    alternates = alternate_candidates(replay, pins, sample)
    return [inspect_act(candidate, ledger, args.archive, args.annex_root, alternates)
            for candidate, ledger in sample]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("replay", "archive", "annex_root", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--corrected-replay", type=Path)
    args = parser.parse_args()
    pins = json.loads((PILOT / "summary.json").read_bytes())["sha256"]
    rows = audit(args.replay, pins, args)
    summary = tally(rows)
    summary["input_sha256"] = pins
    if args.corrected_replay:
        corrected_pins = json.loads((PILOT / "f4/corrected-pins.json").read_bytes())
        corrected = audit(args.corrected_replay, corrected_pins, args)
        summary["corrected"] = tally(corrected)
        summary["corrected"]["input_sha256"] = corrected_pins
        for before, after in zip(rows, corrected, strict=True):
            if before["id"] != after["id"]:
                raise ValueError("Corrected replay order differs from frozen draw")
            before["corrected"] = {key: value for key, value in after.items() if before[key] != value}
            before["corrected"]["availability"] = after["availability"]
            before["corrected"]["assessment"] = after["assessment"]
    raw = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
                  for r in rows).encode()
    summary["rows_sha256"] = sha256(raw).hexdigest()
    summary["sample_sha256"] = sha256((PILOT / "f4/sample.txt").read_bytes()).hexdigest()
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "audit.jsonl").write_bytes(raw)
    (args.output / "audit-summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
