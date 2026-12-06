from overlay.ingest.core.store import JsonlStore


def test_verified_discovery_alias_replaces_matching_metadata_and_replays(tmp_path):
    store = JsonlStore("federal", tmp_path)
    old = {"id": "old", "availability": "metadata_only", "source_url": "archive", "capture": {"sha256": "a"}}
    store.upsert(old)
    alias = {"id": "old", "source_url": "archive", "capture": {"sha256": "a", "retrieved_at": "t1"}, "identity_lookup": {"sha256": "b"}}
    new = {"id": "canonical", "availability": "full_text", "discovery": alias}
    assert store.upsert(new) == "updated"
    assert store.ids() == ["canonical"]
    assert store.upsert({**new, "discovery": {**alias, "capture": {"sha256": "a", "retrieved_at": "t2"}}}) == "duplicate"


def test_discovery_alias_cannot_replace_a_different_capture(tmp_path):
    store = JsonlStore("federal", tmp_path)
    store.upsert({"id": "old", "availability": "metadata_only", "source_url": "archive", "capture": {"sha256": "a"}})
    store.upsert({"id": "new", "availability": "full_text", "discovery": {"id": "old", "source_url": "archive", "capture": {"sha256": "other"}, "identity_lookup": {"sha256": "b"}}})
    assert set(store.ids()) == {"old", "new"}


def test_metadata_refresh_preserves_previously_stored_full_text(tmp_path):
    store = JsonlStore("federal", tmp_path)
    original = {"id": "law", "availability": "full_text", "text": "Art. 1º", "capture": {"sha256": "a"}}
    store.upsert(original)
    store.save()
    store = JsonlStore("federal", tmp_path)
    store.upsert({"id": "law", "availability": "metadata_only", "text": ""})
    store.save()
    assert JsonlStore("federal", tmp_path).records() == [original]
