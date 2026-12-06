"""Shared assertions for a state's frozen publisher inventory and capture fixtures."""
from overlay.ingest.core.runner import FailedRecord, InventoryResult


def check_snapshot(result: InventoryResult, *, full, metadata, failed, index_digest):
    """Validate IDs and capture digests against fixture expectations independent of the adapter."""
    full_ids = set(full)
    assert full_ids.isdisjoint(metadata) and full_ids.isdisjoint(failed) and metadata.isdisjoint(failed)
    expected_ids = full_ids | metadata | failed
    assert result.inventory_count == len(expected_ids)
    documents = list(result.documents)
    failures = list(result.failures)
    indexed = {act["id"]: act for act in documents}
    assert indexed.keys() == full_ids | metadata
    assert len(documents) + len(failures) == len(expected_ids)
    failure_ids = set()
    for failure in failures:
        if isinstance(failure, FailedRecord):
            failure = vars(failure)
        assert failure["source_url"] and failure["error"]
        failure_ids.add(failure["id"])
    assert failure_ids == failed
    for uid, act in indexed.items():
        assert act["source_url"].startswith("https://")
        assert act["status"] in {"in_force", "revoked", "unknown", "not_yet_in_force"}
        if uid in full:
            assert act["availability"] == "full_text" and act["text"].strip()
            assert act["capture"]["sha256"] == full[uid]
            assert act["capture"]["role"] in {"original_text", "consolidated_text"}
        else:
            assert act["availability"] == "metadata_only" and not act["articles"]
            assert act["capture"]["role"] == "inventory" and act["capture"]["sha256"] == index_digest
    return indexed


def check_publisher_capture(adapter, capture, *, digest, body_contains=(), article_contains=None,
                            revoked=(), surviving=()):
    """Replay publisher wording, annex boundaries and scoped repeal from frozen source bytes."""
    assert capture.sha256 == digest
    doc = adapter.parse(capture)
    assert doc["id"] == capture.act["id"]
    assert doc["availability"] == "full_text"
    assert doc["capture"]["sha256"] == digest
    assert all(text in doc["text"] for text in body_contains)
    articles = {a["number"]: a for a in doc["articles"]}
    for number, excerpt in (article_contains or {}).items():
        assert excerpt in articles[number]["text"]
    for number in revoked:
        assert articles[number].get("status") == "revoked"
    for number in surviving:
        assert articles[number].get("status") != "revoked"
