"""Join retained constitutional editions to existing ALESP publisher IDs."""
import hashlib

from overlay.ingest.constitutions import INVENTORY, replay

# Both publisher IDs already occur in normas.xml. Receipts are edition witnesses,
# never a source of new inventory rows.
RECEIPTS = {
    "155101": ("SP/receipt.json", "f2a12b9d9edf67a1b2bc07e78fc33f70350b0987e40e228aedc0db7ebcd0d1ca"),
    "201948": ("SP/1967/receipt.json", "eef62ffd134ea55dbd0196561d9729430b492d42501de50c606d37f07cbbce26"),
}


def with_constitution(doc):
    key = str(doc.get("id_norma", ""))
    if key not in RECEIPTS:
        return doc
    from overlay.ingest.parsers.constitutional_editions import normalize_edition

    name, digest = RECEIPTS[key]
    path = INVENTORY / name
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"ALESP constitutional edition receipt mismatch for {key}")
    record = replay(path)
    if (record["id_norma"] != key or doc["doc_type"] != "constituicao"
            or doc["date"] != record["promulgation_date"] or doc["source_id"] != "sp_estadual"):
        raise ValueError(f"ALESP inventory and constitutional edition identity differ for {key}")
    prior = doc.get("capture", {})
    if doc.get("availability") == "full_text" and prior.get("sha256") != record["source_sha256"]:
        return doc  # An independently captured publication may have newer wording.
    manifest = {k: doc[k] for k in ("source_id", "jurisdiction", "schema_version")}
    edition = normalize_edition(dict(record, receipt=name), dict(manifest, licence_note=doc["licence"]))
    if edition["availability"] != "full_text":
        raise ValueError(f"Incomplete ALESP constitutional edition for {key}")
    if any(isinstance(a, dict) and a.get("versions") for a in doc.get("articles", [])):
        # The same capture may already carry independently verified amendment history.
        return {**doc, "edition_evidence": edition["edition_evidence"]}
    fields = ("title", "text", "articles", "capture", "status", "consolidated",
              "availability", "source_url", "fetched_at", "edition_evidence")
    result = {**doc, **{k: edition[k] for k in fields}}
    if prior.get("role") == "inventory":
        result["status_evidence"] = {"source_url": doc["source_url"], "capture": prior, "title": doc["title"]}
    if doc.get("source_situation") == "5":
        result["status"] = "revoked"
    result.pop("acquisition_status", None)
    return result
