"""Reconcile official ALERJ catalog records and their captured operative text."""
import argparse
from collections import Counter
import json
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from overlay.ingest.core.runner import REPO_ROOT
from overlay.ingest.parsers.rj_estadual.identity import aliases_by_publisher_id, publisher_id
from overlay.ingest.parsers.rj_estadual.pagination import enumerate_pages
from overlay.ingest.parsers.rj_estadual.parser import parse, parse_inventory


def reconcile(catalog, act_archive, manifest, pages):
    index = enumerate_pages(catalog, limit=pages)
    acts = parse_inventory(act_archive, manifest)
    records = {}
    for key, row in index["records"].items():
        status = index["statuses"][key]
        records[key] = dict(number=row["number"], year=row["year"], status=status["status"],
                            source=status["evidence"], bucket="metadata_only")
        if "reason" in status:
            records[key].update(bucket="failed", reason=status["reason"])
    # A historical window may share the act archive with a longer frozen catalogue.
    # Ignore later pages only when their publisher IDs appear in that catalogue.
    known = records
    query = manifest["index_count_query"]
    if pages < query.get("catalogue_pages", pages):
        known = enumerate_pages(REPO_ROOT / query["catalogue_archive"], limit=query["catalogue_pages"])["records"]
    for failure in acts.failures:
        if failure.id not in records and failure.id in known:
            continue
        if failure.id not in records:
            raise ValueError("captured act is outside the frozen catalog")
        records[failure.id].update(bucket="failed", reason=failure.error, act_url=failure.source_url)
    documents = list(acts.documents)
    captured_ids = {urlsplit(doc["source_url"]).path.rsplit("/", 1)[-1].lower() for doc in documents}
    for receipt in [query["capture"], *query.get("additional_captures", [])]:
        key = urlsplit(receipt["url"]).path.rsplit("/", 1)[-1].lower()
        if key not in records:
            continue
        if key in captured_ids:
            raise ValueError("duplicate ALERJ publisher act ID")
        captured_ids.add(key)
        per_act = {**manifest, "index_count_query": {"capture": receipt}}
        documents.extend(parse(Path(act_archive).parent / receipt["filename"], per_act))
    for doc in documents:
        key = urlsplit(doc["source_url"]).path.rsplit("/", 1)[-1].lower()
        if key not in records and key in known:
            if (known[key]["number"], known[key]["year"]) != (doc["number"], int(doc["date"][:4])):
                raise ValueError("catalog and act identities disagree")
            continue
        if key not in records or (doc["availability"] == "full_text" and not doc["articles"]):
            raise ValueError("act has no matching catalog record or verified articles")
        row = records[key]
        if row["number"] != doc["number"] or row["year"] != int(doc["date"][:4]):
            raise ValueError("catalog and act identities disagree")
        if row["status"] != doc["status"]:
            row.update(status="unknown", status_conflict=doc.get("status_evidence"))
        if doc.get("metadata_only_reason"):
            row["reason"] = doc["metadata_only_reason"]
        row.update(bucket=doc["availability"], article_count=len(doc["articles"]), act_sha256=doc["capture"]["sha256"])
    aliases = {}
    for alias_id, doc in aliases_by_publisher_id(documents).items():
        if alias_id not in records:
            continue
        canonical_id = publisher_id(doc["source_url"])
        if canonical_id not in records:
            raise ValueError("ALERJ alias precedes its canonical catalogue record")
        canonical, alias = records[canonical_id], records[alias_id]
        if (canonical["number"], canonical["year"]) != (alias["number"], alias["year"]):
            raise ValueError("ALERJ alias catalogue identity mismatch")
        if canonical["status"] != alias["status"]:
            canonical.update(status="unknown", alias_status_conflict=alias["source"])
        aliases[alias_id] = canonical_id
        del records[alias_id]
    return {
        "inventory_count": len(records),
        **({"publisher_record_count": index["count"], "publisher_aliases": aliases} if aliases else {}), "catalog_complete": index["complete"],
        "next_publisher_offset": index["next_start"],
        "buckets": {b: sum(r["bucket"] == b for r in records.values())
                    for b in ("full_text", "metadata_only", "failed")},
        "metadata_only_reasons": dict(sorted(Counter(
            row.get("reason", "no_verified_original_in_import")
            for row in records.values() if row["bucket"] == "metadata_only"
        ).items())),
        "statuses": dict(sorted(Counter(r["status"] for r in records.values()).items())),
        "failed_records": [
            dict(publisher_id=key, number=row["number"], year=row["year"], reason=row["reason"],
                 source_url=row.get("act_url") or index["records"][key]["url"])
            for key, row in records.items() if row["bucket"] == "failed"
        ],
        "records": records,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("catalog", type=Path)
    cli.add_argument("acts", type=Path)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("--pages", required=True, type=int)
    cli.add_argument("--summary", action="store_true")
    args = cli.parse_args()
    report = reconcile(args.catalog, args.acts, yaml.safe_load(args.manifest.read_bytes()), args.pages)
    if args.summary:
        report.pop("records")
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
