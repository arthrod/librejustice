from overlay.ingest.core.store import JsonlStore


def observation(urn, aid=31199, availability="metadata_only", **extra):
    evidence = {"publisher_id": aid, "source_url": "http://webservices.assembleia.pr.leg.br/api/public/norma-legal/filtrar",
                "capture": {"sha256": "4" * 64, "role": "inventory"}}
    return {"id": urn, "doc_type": "lei", "alep_evidence": evidence, "availability": availability, **extra}


def test_verified_metadata_alias_migrates_on_first_replay_and_is_idempotent(tmp_path):
    store = JsonlStore("pr_estadual", tmp_path)
    store.upsert(observation("old-published-date-id"))
    store.save()
    store = JsonlStore("pr_estadual", tmp_path)
    correct = observation("enactment-id", publisher_id="10064")
    assert store.upsert(correct) == "updated"
    assert store.ids() == ["enactment-id"]
    assert store.upsert(correct) == "duplicate"


def test_migration_preserves_other_publisher_records_and_older_article_text(tmp_path):
    store = JsonlStore("pr_estadual", tmp_path)
    store.upsert(observation("different-act", aid=31000))
    store.upsert(observation("old-full", availability="full_text", text="Art. 1º"))
    store.upsert(observation("other-casa-civil", publisher_id="other"))
    store.upsert(observation("correct", publisher_id="10064"))
    assert set(store.ids()) == {"different-act", "old-full", "other-casa-civil", "correct"}
