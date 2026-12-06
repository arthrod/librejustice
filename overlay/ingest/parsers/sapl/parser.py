"""Normalize a local SAPL inventory through the shared ingestion runner."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from overlay.ingest.core.runner import InventoryResult
from overlay.ingest.parsers.commencement import publication_clause
from overlay.ingest.parsers.statutory_articles import start_article
from overlay.verification.ro_publication import verified_publication
from .inventory import state_tier
from .records import survey_document, is_bill, normalize_record, original_link_status
from .replay import replay_inventory



def _acre_originals(inventory):
    from .ac_progress import replay

    results, binding, *_ = replay(inventory / "acquisition")
    if sha256((inventory / "manifest.json").read_bytes()).hexdigest() != binding["manifest_sha256"]:
        raise ValueError("Acre acquisitions are bound to a different inventory")
    return {item["id"]: item for item in results if item["bucket"] == "full_text"}


def _apply_acre_original(document, original):
    receipt = original["receipt"]
    if document["inventory_page"]["sha256"] != original["page_sha256"]:
        raise ValueError("Acre capture belongs to a different inventory page")
    media_type = {"pdf": "application/pdf", "doc": "application/msword",
                  "rtf": "application/rtf"}.get(original["kind"], "application/octet-stream")
    articles = []
    if original["reason"] == "verified_original_text":
        boundaries = original["evidence"]["article_lines"]
        lines = original["text"].split("\n")
        articles = [start_article(str(number), "\n".join(lines[first:after]).strip(), [])
                    for number, (first, after) in enumerate(zip(boundaries, boundaries[1:]), 1)]
    document.pop("metadata_only_reason")
    document.update(
        text=original["text"], articles=articles, availability="full_text", source_url=receipt["url"],
        fetched_at=receipt["fetched_at"],
        capture=dict(sha256=receipt["sha256"], media_type=media_type,
                     role="original_text", retrieved_at=receipt["fetched_at"]),
    )
    act_date, published = document.get("date"), document.get("publication_date")
    if act_date and published and published >= act_date:
        dates = publication_clause(articles, published)
        if dates:
            document.update(dates, publication_source=document["inventory_page"]["url"])

def parse_snapshot(raw_input, manifest, *, include_acquisition=True):
    uf = manifest["source_id"].removesuffix("_estadual")
    if uf in ("al", "am") and Path(raw_input).is_file():
        doc = survey_document(manifest, raw_input)
        return InventoryResult(1, [doc], index_count=manifest["index_count_query"]["inventory_count"]), {"status": "partial", "unique_ids": 1}
    evidence, captured = replay_inventory(uf, Path(raw_input))
    excluded = []
    eligible = []
    link_counts = {tier: Counter() for tier in ("A", "B", "C")}
    for entry in captured:
        if is_bill(entry.row):
            # An incompatible title on a reviewed law is an identity conflict.
            if uf == "ro":
                verified_publication(entry.row)
            excluded.append({"id": entry.row["id"], "page": entry.page,
                             "page_url": entry.page_url, "page_sha256": entry.page_sha256,
                             "reason": "bill"})
        else:
            eligible.append(entry)
            link_counts[state_tier(entry.row)][original_link_status(entry.row)] += 1
    evidence["original_links_by_tier"] = {tier: dict(counts) for tier, counts in link_counts.items()}
    evidence["excluded"] = excluded
    evidence["eligible_observed"] = len(eligible)
    inventory = Path(raw_input)
    originals = {}
    if uf == "ac" and include_acquisition and (inventory / "acquisition").is_dir():
        originals = _acre_originals(inventory)
        encoded = json.dumps(originals, sort_keys=True, ensure_ascii=False).encode("utf-8")
        evidence["acquisition"] = {"full_text": len(originals), "sha256": sha256(encoded).hexdigest()}

    def documents():
        for entry in eligible:
            document = normalize_record(uf, entry.row, entry.page, entry.page_sha256, manifest,
                                        include_acquisition=include_acquisition)
            if entry.row["id"] in originals and document.get("availability") == "metadata_only":
                _apply_acre_original(document, originals[entry.row["id"]])
            yield document

    return InventoryResult(inventory_count=len(eligible), index_count=evidence["total_entries"],
                           documents=documents()), evidence


def parse(raw_input, manifest):
    return parse_snapshot(raw_input, manifest)[0].documents
