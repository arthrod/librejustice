"""Build a new offline ALESP Tier A candidate from preserved publisher captures."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path

import yaml

from overlay.ci.alesp_sample import inventory_rows
from overlay.ci.full_content import STATE_INVENTORY, content_gap
from overlay.ci.state_capture_replay import CaptureVerifier
from overlay.ci.state_edition_coverage import EditionCoverage
from overlay.ci.state_recovery_coverage import audit_candidate
from overlay.ingest.core.store import previous_alesp_ids
from overlay.ingest.parsers.sp_estadual.acquire import source_urls
from overlay.ingest.parsers.sp_estadual.alesp import parse_alesp_normas_xml
from overlay.ingest.parsers.sp_estadual.replay_editions import discover_editions, stream_rows


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode() + b"\n"


def new_output(directory, protected):
    directory = directory.resolve()
    if any(directory == p.resolve() or directory.is_relative_to(p.resolve()) for p in protected):
        raise ValueError("Output overlaps an input store")
    directory.mkdir(mode=0o700)
    return directory


def write_candidate(baseline, candidate, replacements, prior_rows=None):
    verified = {}
    with baseline.open("rb") as original, candidate.open("xb") as result:
        for line in original:
            key = str(json.loads(line)["id_norma"])
            if key in replacements:
                if prior_rows is not None:
                    prior_rows.write(line)
                line = encoded(replacements[key])
                verified[key] = hashlib.sha256(line).hexdigest()
            result.write(line)
    return verified


def prospects(kind, key, row):
    if kind == "acquisition":
        if row["state"] == "captured":
            yield {"id_norma": key, "source_url": row["url"], "capture": {
                "sha256": row["sha"], "retrieved_at": row["fetched"], "role": "original_text"}}
        return
    if row.get("availability") == "full_text":
        yield row
    for field in ("official_body_capture", "gazette_page_capture", "pending_capture_review"):
        proof = row.get(field)
        if proof:
            yield {**row, "source_url": proof.get("url"), "capture": {
                "role": "original_text", "sha256": proof.get("sha256"),
                "media_type": proof.get("media_type"), "retrieved_at": proof.get("retrieved_at")}}


def frozen_bases(baseline, directory):
    summary, rows = inventory_rows(directory)
    tiers = {key: tier for key, tier, *_ in rows}
    baseline_full = set()
    gaps = {}
    with baseline.open("rb") as src:
        for line in src:
            row = json.loads(line)
            key = str(row["id_norma"])
            if content_gap(row) is None:
                baseline_full.add(key)
            elif tiers[key] == "A":
                gaps[key] = row
    manifest = yaml.safe_load((Path(__file__).resolve().parents[1] / "manifests/sp_estadual.yaml").read_text())
    with gzip.open(directory / "normas.xml.gz", "rb") as stream:
        xml = stream.read()
    if hashlib.sha256(xml).hexdigest() != summary["sha256"]:
        raise ValueError("Frozen XML changed")
    parsed = parse_alesp_normas_xml(xml, manifest, source_url=summary["source_url"], inventory_only=True)
    bases = {row["id_norma"]: row for row in parsed.documents if row["id_norma"] in gaps}
    if parsed.failures or bases.keys() != gaps.keys():
        raise ValueError("Frozen parser could not reconstruct the gap identities")
    for key, base in bases.items():
        old = gaps[key]
        if old["id"] in previous_alesp_ids(base["id"], key):
            base["id"] = old["id"]
        if any(old.get(k) != base.get(k) for k in ("id", "doc_type", "number", "date", "text", "source_url")):
            raise ValueError(f"Baseline metadata differs from the frozen XML for {key}")
        if (old.get("capture") or {}).get("sha256") != summary["sha256"]:
            raise ValueError(f"Baseline inventory capture mismatch for {key}")
        # The XML lacks a retrieval timestamp. Preserve the original inventory receipt.
        base.update(capture=old["capture"], fetched_at=old["fetched_at"])
    return bases, gaps, tiers, baseline_full


def collect(editions, gaps, tiers, baseline_full):
    claims = {}
    sources = []
    for i, edition in enumerate(editions):
        historical = set()
        scanned = 0
        coverage = EditionCoverage(tiers, baseline_full) if edition.kind == "jsonl" else None
        for key, row in stream_rows(edition):
            if coverage:
                coverage.observe(key, row)
            if key not in gaps:
                continue
            scanned += 1
            if row.get("availability") == "full_text":
                historical.add(key)
            for prospect in prospects(edition.kind, key, row):
                capture = prospect.get("capture") or {}
                # Keep different annex inventories and different capture receipts distinct.
                signature = (key, prospect.get("source_url"), encoded(capture),
                             encoded(prospect.get("attachment_captures")), encoded(prospect.get("attachment_listing_capture")),
                             edition.kind == "acquisition")
                if signature not in claims:
                    claims[signature] = (prospect, set())
                claims[signature][1].add(i)
        sources.append({"kind": edition.kind, "paths": [str(p) for p in edition.aliases],
                        "sha256": edition.sha256, "gap_rows": scanned, "claimed_full_ids": sorted(historical)})
        if coverage:
            sources[-1]["coverage"] = coverage.result()
    return claims, sources


def read_reviews(state, inventory):
    """Bind every review to its frozen XML and the archived publisher ID-to-URL listing."""
    reviews = json.loads((inventory / "recovery-572-reviewed.json").read_text())
    if reviews["inventory_sha256"] != json.loads((inventory / "summary.json").read_text())["sha256"]:
        raise ValueError("Capture reviews refer to another official inventory")
    reviewed = set()
    for record in reviews["captures"]:
        with gzip.open(state / record["catalog_page"], "rb") as stream:
            page = stream.read()
        if hashlib.sha256(page).hexdigest() != record["catalog_sha256"]:
            raise ValueError(f"Reviewed catalog page digest mismatch for {record['id_norma']}")
        if not any(str(row["idNorma"]) == record["id_norma"] and record["url"] in source_urls(row)
                   for row in json.loads(page)["content"]):
            raise ValueError(f"Unbound reviewed URL for {record['id_norma']}")
        reviewed.add(tuple(record[field] for field in ("id_norma", "url", "sha256", "text_sha256", "scope")))
    return reviewed


def build(state, unified, baseline, output, inventory=STATE_INVENTORY):
    output = new_output(output, [state, unified, baseline.parent, inventory])
    bases, gaps, tiers, baseline_full = frozen_bases(baseline, inventory)
    editions = discover_editions(state, unified)
    claims, sources = collect(editions, gaps, tiers, baseline_full)
    reviewed = read_reviews(state, inventory)
    results = defaultdict(dict)
    outcomes = Counter()
    with CaptureVerifier(state) as verifier, (output / "capture-audit.jsonl").open("xb") as ledger:
        for signature, (row, refs) in claims.items():
            key, url, capture, attachments, listing, acquisition = signature
            proof = row.get("capture") or {}
            event = {"id_norma": key, "url": url, "sha256": proof.get("sha256"), "editions": sorted(refs),
                     "receipt_sha256": hashlib.sha256(capture + attachments + listing).hexdigest(),
                     "retrieved_at": proof.get("retrieved_at")}
            try:
                fresh = verifier.replay(bases[key], row, acquisition=acquisition)
            except ValueError as exc:
                event["outcome"] = str(exc)
            else:
                if content_gap(fresh):
                    raise ValueError(f"Verifier returned an incomplete row for {key}")
                fresh["acquisition_status"] = "verified"
                digest = hashlib.sha256(fresh["text"].encode()).hexdigest()
                event["text_sha256"] = digest
                if (key, url, proof.get("sha256"), digest, fresh["capture"]["role"]) in reviewed:
                    # Prefer the baseline's own capture timestamp for identical text;
                    # break ties by row bytes independently of edition discovery order.
                    prior_stamp = (gaps[key].get("official_body_capture") or {}).get("retrieved_at")
                    def rank(document):
                        return document["fetched_at"] != prior_stamp, encoded(document)
                    previous = results[key].get(digest)
                    if previous is None or rank(fresh) < rank(previous):
                        results[key][digest] = fresh
                    event["outcome"] = "verified"
                else:
                    event["outcome"] = "requires_completeness_review"
            outcomes[event["outcome"]] += 1
            ledger.write(encoded(event))
    conflicts = sorted(key for key, by_text in results.items() if len(by_text) > 1)
    replacements = {key: next(iter(by_text.values())) for key, by_text in results.items() if len(by_text) == 1}
    candidate = output / "sp_estadual.jsonl"
    partial = candidate.with_suffix(".partial")
    with (output / "replaced-baseline-rows.jsonl").open("xb") as prior_rows:
        verified = write_candidate(baseline, partial, replacements, prior_rows)
    audit = audit_candidate(baseline, partial, verified, inventory)
    audit["changed_fields"] = {
        key: sorted(field for field in old.keys() | replacements[key].keys()
                    if old.get(field) != replacements[key].get(field))
        for key, old in gaps.items() if key in replacements
    }
    audit.update(baseline_gap_ids=len(gaps), distinct_claims=len(claims), outcomes=outcomes,
                 conflicting_verified_bodies=conflicts, editions=sources, verified_lines=verified)
    report_file = output / "report.partial"
    report_file.write_bytes(json.dumps(audit, sort_keys=True, indent=2).encode() + b"\n")
    partial.rename(candidate)
    report_file.rename(output / "report.json")
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("state", "unified", "baseline", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = build(**vars(args))
    print(json.dumps(dict(candidate_sha256=report["candidate"]["sha256"], gains=report["verified_gain_ids"])))


if __name__ == "__main__":
    main()
