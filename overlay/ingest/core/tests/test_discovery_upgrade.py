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


def test_state_identifier_migration_preserves_old_full_text(tmp_path):
    store = JsonlStore("sp_estadual", tmp_path)
    old = "urn:lex:br;sao.paulo:estadual:decreto:1991-01-02;0"
    new = "urn:jl:sp_estadual:decreto:1991-01-02;seq-alesp-42"
    original = dict(id=old, id_norma="42", availability="full_text", text="Art. 1º")
    store.upsert(original)
    store.upsert(dict(id=new, id_norma="42", availability="metadata_only"))
    assert store.records() == [dict(original, id=new)]


def test_alesp_inventory_revocation_updates_status_and_keeps_text_capture(tmp_path):
    store = JsonlStore("sp_estadual", tmp_path)
    original = dict(id="law", id_norma="12", availability="full_text", status="in_force",
                    text="Art. 1º", capture={"role": "original_text", "sha256": "a" * 64})
    store.upsert(original)
    inventory = dict(id="law", id_norma="12", availability="metadata_only", source_situation="5",
                     status="revoked", capture={"role": "inventory", "sha256": "b" * 64},
                     source_url="https://www.al.sp.gov.br/norma/12")
    assert store.upsert(inventory) == "updated"
    stored, = store.records()
    assert stored["status"] == "revoked" and stored["capture"] == original["capture"]
    assert stored["status_evidence"]["capture"] == inventory["capture"]
    assert store.upsert(inventory) == "duplicate"


def test_alesp_inventory_corrects_legacy_force_without_replacing_text(tmp_path):
    store = JsonlStore("sp_estadual", tmp_path)
    original = dict(id="law", id_norma="12", availability="full_text", status="in_force",
                    text="Art. 1º", capture={"role": "original_text", "sha256": "a" * 64})
    store.upsert(original)
    inventory = dict(id="law", id_norma="12", availability="metadata_only", source_situation="1",
                     status="unknown", capture={"role": "inventory", "sha256": "b" * 64},
                     source_url="https://www.al.sp.gov.br/norma/12")
    assert store.upsert(inventory) == "updated"
    stored, = store.records()
    assert stored["status"] == "unknown" and stored["capture"] == original["capture"]
    assert stored["status_evidence"]["capture"] == inventory["capture"]
    assert store.upsert(inventory) == "duplicate"
