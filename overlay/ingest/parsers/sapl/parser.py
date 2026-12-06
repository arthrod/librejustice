"""Normalize a local SAPL inventory through the shared ingestion runner."""
from collections import Counter
from pathlib import Path

from overlay.ingest.core.runner import InventoryResult
from overlay.verification.ro_publication import verified_publication
from .inventory import state_tier
from .records import survey_document, is_bill, normalize_record, original_link_status
from .replay import replay_inventory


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
    documents = (normalize_record(uf, entry.row, entry.page, entry.page_sha256, manifest,
                                  include_acquisition=include_acquisition)
                 for entry in eligible)
    return InventoryResult(inventory_count=len(eligible), index_count=evidence["total_entries"],
                           documents=documents), evidence


def parse(raw_input, manifest):
    return parse_snapshot(raw_input, manifest)[0].documents
