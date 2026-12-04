"""Verify acquisition evidence against its compressed, URL-addressed municipal captures."""
import gzip
import hashlib


def verify_document_sources(state, doc):
    sources = [(doc["source_url"], doc["capture"]["sha256"])]
    for field in ("status_evidence", "status_lookup", "conflicting_status_evidence", "publisher_identity"):
        if evidence := doc.get(field):
            sources.append((evidence["source_url"], evidence["sha256"]))
    if original := doc.get("original_facsimile"):
        for receipt in (original, *original.get("alternate_originals", ())):
            sources.append((receipt["source_url"], receipt["sha256"]))
            if "catalogue_url" in receipt:
                sources.append((receipt["catalogue_url"], receipt["catalogue_sha256"]))
            if "prefeitura_url" in receipt:
                sources.append((receipt["prefeitura_url"], receipt["prefeitura_sha256"]))

    for url, expected in dict.fromkeys(sources):
        key = hashlib.sha256(url.encode()).hexdigest()
        with gzip.open(state / "captures" / key[:2] / (key + ".gz"), "rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"Original capture digest changed for {doc['id']}: {url}")
