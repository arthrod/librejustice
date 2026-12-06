"""Independently reconcile Q1 results against the frozen sample and archived evidence."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import unicodedata


def read_rows(path):
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        key = row["id_norma"]
        if not re.fullmatch(r"[0-9]+", key) or key in rows:
            raise ValueError(f"{path.name}: invalid or duplicate id_norma {key!r}")
        rows[key] = row
    return rows


def digest(data):
    return hashlib.sha256(data).hexdigest()


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def verify_row(root, row, result):
    key = row["id_norma"]
    doc = row.get("record") or {}
    frozen = normalized(doc.get("text") or "") if doc.get("availability") == "full_text" else ""
    if result.get("frozen_text_present") is not bool(frozen):
        raise ValueError(f"{key}: frozen text availability differs")
    target = doc.get("source_url") or row.get("inventory_url")
    if doc.get("availability") == "metadata_only":
        target = (doc.get("official_body_capture") or {}).get("url") or target
    if result.get("url") != target:
        raise ValueError(f"{key}: result URL differs from frozen publisher provenance")
    ref = result.get("capture")
    fresh_digest = result.get("fresh_normalized_sha256")
    suffix = "-body" if target != doc.get("source_url") else ""
    receipt_path = root / "receipts" / f"{key}{suffix}.json"
    if not ref and receipt_path.exists():
        raise ValueError(f"{key}: result omits an archived capture")
    if ref:
        sha = ref.get("sha256", "")
        if ref.get("url") != target or not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError(f"{key}: invalid capture receipt")
        archived = json.loads(receipt_path.read_bytes())
        for field in ("url", "retrieved_at", "http_status", "sha256"):
            if archived.get(field) != ref.get(field):
                raise ValueError(f"{key}: capture differs from archived receipt")
        if digest((root / "blobs" / sha).read_bytes()) != sha:
            raise ValueError(f"{key}: raw body digest differs")
        if result.get("fresh_body_sha256", sha) != sha:
            raise ValueError(f"{key}: comparison used different bytes from capture")
        retrieved_at = datetime.fromisoformat(ref["retrieved_at"])
        if retrieved_at.utcoffset() is None:
            raise ValueError(f"{key}: capture timestamp lacks timezone")
        if doc.get("fetched_at") and retrieved_at <= datetime.fromisoformat(doc["fetched_at"]):
            raise ValueError(f"{key}: capture predates frozen record")
    fresh = ""
    if fresh_digest:
        if not ref or ref["http_status"] != 200:
            raise ValueError(f"{key}: fresh text without a successful capture")
        fresh = normalized((root / "texts" / f"{key}.txt").read_text(encoding="utf-8"))
        if not fresh or digest(fresh.encode()) != fresh_digest:
            raise ValueError(f"{key}: fresh normalized text digest differs")
    if result.get("alternate_view"):
        alternate = normalized((root / "texts" / f"{key}.alternate.txt").read_text(encoding="utf-8"))
        if not fresh or not alternate or digest(alternate.encode()) != result.get("alternate_normalized_sha256"):
            raise ValueError(f"{key}: alternate edition text digest differs")
    if "fresh_text_present" in result and result["fresh_text_present"] is not bool(fresh):
        raise ValueError(f"{key}: fresh text availability differs")
    if "frozen_normalized_sha256" in result:
        expected = digest(frozen.encode()) if frozen else None
        if result["frozen_normalized_sha256"] != expected:
            raise ValueError(f"{key}: frozen normalized text digest differs")
    status = result["status"]
    if not result.get("reason"):
        raise ValueError(f"{key}: disposition lacks a reason")
    if fresh and frozen:
        expected_status = "match" if fresh == frozen else "mismatch"
    elif fresh or (not frozen and result["reason"] == "frozen_act_identity_unavailable"):
        expected_status = "missing_frozen_text"
    else:
        expected_status = "missing_fresh_text"
    if status != expected_status:
        raise ValueError(f"{key}: reported {status}, found {expected_status}")
    if status == "mismatch":
        i = next((j for j, (a, b) in enumerate(zip(frozen, fresh)) if a != b),
                 min(len(frozen), len(fresh)))
        triage = result.get("triage") or {}
        if (triage.get("first_different_character") != i
                or triage.get("frozen_context") != frozen[max(0, i-64):i+112]
                or triage.get("fresh_context") != fresh[max(0, i-64):i+112]):
            raise ValueError(f"{key}: mismatch triage does not locate the difference")


def metrics(rows):
    statuses = Counter(r["status"] for r in rows)
    compared = statuses["match"] + statuses["mismatch"]
    return {
        "selected": len(rows), "with_frozen_text": sum(r["frozen_text_present"] for r in rows),
        "with_fresh_text": sum(bool(r.get("fresh_normalized_sha256")) for r in rows),
        "compared": compared, "statuses": statuses,
        "mismatch_fraction_of_compared": statuses["mismatch"] / compared if compared else None,
        "gaps": Counter(r["reason"] for r in rows if r["status"].startswith("missing_")),
    }


def audit(root, sample):
    cohort = read_rows(sample)
    results = read_rows(root / "results.jsonl")
    if not cohort or results.keys() != cohort.keys():
        raise ValueError("Missing or surplus result IDs")
    marker = root / "cohort.sha256"
    if marker.exists():
        packed = (json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
                  for row in cohort.values())
        if digest("".join(packed).encode()) != marker.read_text().strip():
            raise ValueError("Sample differs from pinned cohort digest")
    tiers = defaultdict(list)
    strata = defaultdict(list)
    labels = ("tier", "decade", "id_tipo")
    for key, row in cohort.items():
        result = results[key]
        if any(result[k] != row[k] for k in labels):
            raise ValueError(f"{key}: stratum differs")
        verify_row(root, row, result)
        tiers[row["tier"]].append(result)
        strata[tuple(row[k] for k in labels)].append(result)
    return {
        "total": metrics(list(results.values())),
        "tiers": {tier: metrics(rows) for tier, rows in sorted(tiers.items())},
        "strata": [dict(tier=tier, decade=decade, id_tipo=kind, **metrics(rows))
                   for (tier, decade, kind), rows in sorted(strata.items())],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--sample", type=Path, help="defaults to sample.jsonl in the archive")
    args = parser.parse_args()
    print(json.dumps(audit(args.archive, args.sample or args.archive / "sample.jsonl"),
                     ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
