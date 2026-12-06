import gzip
import json
import sqlite3

import pytest

from overlay.ingest.parsers.sp_estadual.replay_editions import discover_editions, stream_rows


def test_content_groups_and_id_filter(tmp_path):
    state, unified = tmp_path / "state", tmp_path / "unified"
    for directory, act in [(state / "first", "87"), (unified / "same", "87"),
                           (unified / "different", "78")]:
        directory.mkdir(parents=True)
        (directory / "sp_estadual.jsonl").write_text(json.dumps({"id_norma": act}) + "\n")
    (unified / "latest").symlink_to(unified / "same", target_is_directory=True)
    editions = discover_editions(state, unified)
    assert len(editions) == 2
    pair = next(e for e in editions if len(e.aliases) == 2)
    assert list(stream_rows(pair, {"78"})) == []
    assert list(stream_rows(pair, {"87"})) == [("87", {"id_norma": "87"})]


def test_raw_ledger_and_unpublished_cache(tmp_path):
    cache = tmp_path / "state/normalized-cache/01"
    cache.mkdir(parents=True)
    with gzip.open(cache / "01.json.gz", "wt") as out:
        json.dump([{"id_norma": "4"}, "verified"], out)
    source = tmp_path / "state/acquisition.sqlite"
    with sqlite3.connect(source) as db:
        db.execute("create table acts (id text, sha text)")
        db.execute("insert into acts values ('4','abc')")
    (tmp_path / "unified").mkdir()
    editions = {e.kind: e for e in discover_editions(tmp_path / "state", tmp_path / "unified")}
    assert list(stream_rows(editions["cache"])) == [("4", {"id_norma": "4"})]
    assert list(stream_rows(editions["acquisition"])) == [("4", {"id": "4", "sha": "abc"})]
    source.with_name(source.name + "-wal").write_bytes(b"nonempty")
    with pytest.raises(ValueError, match="WAL"):
        list(stream_rows(editions["acquisition"]))


def test_malformed_unwanted_rows_are_not_silently_skipped(tmp_path):
    state, unified = tmp_path / "state", tmp_path / "unified"
    state.mkdir()
    unified.mkdir()
    (state / "sp_estadual.jsonl").write_text('{"id":"urn:jl:unusable"}\n')
    (edition,) = discover_editions(state, unified)
    with pytest.raises(ValueError, match="row 1 has invalid id_norma"):
        list(stream_rows(edition, {"19"}))


def test_changed_edition_is_rejected_even_if_still_valid_json(tmp_path):
    state, unified = tmp_path / "state", tmp_path / "unified"
    state.mkdir()
    unified.mkdir()
    path = state / "sp_estadual.jsonl"
    path.write_text('{"id_norma":"1"}\n')
    edition, = discover_editions(state, unified)
    path.write_text('{"id_norma":"2"}\n')
    with pytest.raises(ValueError, match="changed during replay"):
        list(stream_rows(edition))
