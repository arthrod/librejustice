"""Combine the frozen ordinary-law catalogue with individually verified originals."""
import hashlib
import json

from overlay.ingest.core.runner import InventoryResult, REPO_ROOT
from .identity import aliases_by_publisher_id, publisher_id
from .pagination import enumerate_pages


def catalogue_snapshot(acts, manifest):
    query = manifest["index_count_query"]
    root = REPO_ROOT / query["catalogue_archive"]
    catalogue = enumerate_pages(root, limit=query["catalogue_pages"])
    documents = list(acts.documents)
    originals = {publisher_id(d["source_url"]): d for d in documents}
    aliases = aliases_by_publisher_id(documents)
    if len(originals) != len(documents):
        raise ValueError("duplicate ALERJ publisher act ID")
    excluded = []
    for key, row in catalogue["records"].items():
        observed = catalogue["statuses"][key]
        evidence = observed["evidence"]
        if "reason" in observed:
            excluded.append({"id": key, "reason": observed["reason"], "source_url": row["url"]})
            continue
        number, year = row["number"], row["year"]
        if key in aliases:
            doc = aliases[key]
            if doc["number"] != number or int(doc["date"][:4]) != year:
                raise ValueError(f"ALERJ alias identity conflict for {key}")
            if doc["status"] != observed["status"]:
                doc.update(status="unknown", catalogue_alias_status_evidence=evidence)
            excluded.append({"id": key, "reason": "verified_publisher_alias",
                             "source_url": row["url"], "canonical_id": doc["id"]})
            continue
        if key in originals:
            doc = originals[key]
            if doc["number"] != number or int(doc["date"][:4]) != year:
                raise ValueError(f"ALERJ catalogue identity conflict for {key}")
            if doc["status"] != observed["status"]:
                doc.update(status="unknown", catalogue_status_evidence=evidence)
            continue
        title = f"Lei nº {number}/{year}"
        if row["summary"]:
            title += " — " + row["summary"]
        documents.append(dict(
            id=f"urn:jl:rj_estadual:alerj:{key}",
            source_id=manifest["source_id"], jurisdiction=manifest["jurisdiction"], doc_type="lei",
            year=year, number=number, date=None, title=title, text="", articles=[],
            availability="metadata_only", metadata_only_reason="no_verified_original_in_import",
            status=observed["status"], status_evidence=evidence, consolidated=False,
            source_url=row["url"], publisher_id=key, fetched_at=observed["retrieved_at"],
            licence=manifest["licence_note"], schema_version=manifest["schema_version"],
            capture=dict(role="inventory", media_type="text/html", sha256=evidence["sha256"],
                         retrieved_at=observed["retrieved_at"]),
        ))
    if len({d["id"] for d in documents}) != len(documents):
        raise ValueError("overlapping ALERJ law identities")
    count = len(documents) + len(acts.failures)
    snapshot_digest = hashlib.sha256()
    for doc in documents:
        snapshot_digest.update(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode())
        snapshot_digest.update(b"\n")
    return InventoryResult(count, documents, acts.failures, index_count=count), {
        "status": "partial", "catalogue_records": catalogue["count"], "excluded": excluded,
        "records_sha256": snapshot_digest.hexdigest(), "eligible_observed": count, "next_start": catalogue["next_start"],
    }
