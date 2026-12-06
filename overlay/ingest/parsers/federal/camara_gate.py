"""Apply the federal publication gate and reconcile F3 against the frozen rows."""
from collections import Counter
from hashlib import sha256
import json

from .camara_annex import apply_reviewed
from .camara_publication import parse_version
from .senate_acquisition import BUCKETS
from .senate_inventory import atomic, encoded


def assess(row, editions, *, errors=(), annex_captures=None):
    """Keep every captured edition, separating usable, incomplete and rejected material."""
    complete, incomplete, rejected = [], [], list(errors)
    for item in editions:
        url, role = item["url"], item["role"]
        try:
            document = parse_version(
                item["raw"], url, role, row, fetched_at=item["fetched_at"],
                annex_urls=item.get("annex_urls", ()),
            )
        except ValueError as exc:
            rejected.append({"url": url, "role": role, "reason": str(exc),
                             "sha256": sha256(item["raw"]).hexdigest()})
            continue
        apply_reviewed(document, role, annex_captures or {}, item["raw"])
        document = {**document, "role": role}
        if document["availability"] == "full_text" and not document.get("publication_gaps"):
            complete.append(document)
        elif document["availability"] == "metadata_only":
            incomplete.append(document)
        else:
            raise ValueError(f"inconsistent publication gate for {url}")
    bucket = "metadata_only"
    if complete:
        bucket = "full_text"
    elif rejected and not incomplete:
        bucket = "failed"
    return {**row, "bucket": bucket, "versions": complete, "incomplete": incomplete, "errors": rejected}


def _index(rows):
    by_id = {}
    for row in rows:
        uid = row["senate_id"]
        if uid in by_id:
            raise ValueError(f"duplicate Senate ID {uid}")
        by_id[uid] = row
    return by_id


def _baseline(path):
    expected = json.loads((path / "summary.json").read_bytes())
    digest = sha256()
    rows = []
    with (path / "acts.jsonl").open("rb") as stream:
        for line in stream:
            digest.update(line)
            if line.strip():
                row = json.loads(line)
                rows.append({key: row[key] for key in ("senate_id", "date", "tier", "type", "bucket")})
    if digest.hexdigest() != expected["ledger_sha256"] or len(rows) != expected["acts"]:
        raise ValueError("F1 baseline ledger digest or row count mismatch")
    return _index(rows), expected["ledger_sha256"]


def _counts(rows):
    tiers = {tier: dict.fromkeys(BUCKETS, 0) for tier in "ABC"}
    for row in rows:
        tiers[row["tier"]][row["bucket"]] += 1
    return tiers


def _delta(before, after):
    old, new = _counts(before), _counts(after)
    return {"before": old, "after": new,
            "full_text_gain": {tier: new[tier]["full_text"] - old[tier]["full_text"] for tier in old}}


def report(records, frozen_rows, baseline_output):
    """Compare like-for-like rows and show acquisition failures independently of prior holdings."""
    baseline, baseline_hash = _baseline(baseline_output)
    selected = _index(frozen_rows)
    acquired = _index(records)
    if acquired.keys() != selected.keys() or not selected.keys() <= baseline.keys():
        raise ValueError("acquired identities differ from the frozen denominator")

    merged = dict(baseline)
    missing = {"original": [], "compiled": []}
    reasons = Counter()
    for uid, row in sorted(acquired.items()):
        for field, expected in selected[uid].items():
            if row.get(field) != expected:
                raise ValueError(f"frozen {field} mismatch for Senate ID {uid}")
        for field in ("date", "tier", "type"):
            if baseline[uid][field] != row[field]:
                raise ValueError(f"frozen {field} mismatch for Senate ID {uid}")
        if baseline[uid]["bucket"] != "full_text":
            merged[uid] = row
        for role in missing:
            if not any(item["role"] == role for item in row["versions"]):
                missing[role].append(uid)
        for item in row["incomplete"]:
            reasons.update({gap["reason"] for gap in item["publication_gaps"]})

    def selected_delta(ids):
        return _delta((baseline[uid] for uid in ids), (merged[uid] for uid in ids))

    years = {}
    for year in sorted({row["date"][:4] for row in selected.values()}):
        ids = [uid for uid, row in selected.items() if row["date"][:4] == year]
        years[year] = {**selected_delta(ids), "acts": len(ids),
                       "acquisition": _counts(acquired[uid] for uid in ids)}
    return {"frozen_acts": len(baseline), "matched_acts": len(selected),
            "baseline_ledger_sha256": baseline_hash, "matched": selected_delta(selected),
            "all_frozen": _delta(baseline.values(), merged.values()),
            "acquisition": _counts(acquired.values()), "matched_years": years,
            "missing_complete_version": missing, "incomplete_edition_reasons": dict(reasons)}


def write_results(output, records, frozen_rows, baseline_output):
    records = sorted(records, key=lambda row: row["senate_id"])
    result = report(records, frozen_rows, baseline_output)
    ledger = b"".join(encoded(row) for row in records)
    result["ledger_sha256"] = sha256(ledger).hexdigest()
    atomic(output / "acts.jsonl", ledger)
    atomic(output / "summary.json", encoded(result))
    return result
