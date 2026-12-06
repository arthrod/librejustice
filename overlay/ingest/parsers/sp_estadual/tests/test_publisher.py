import json
import sqlite3

from overlay.ingest.parsers.sp_estadual import publisher


def test_published_edition_and_receipt_refer_to_one_frozen_inventory(tmp_path, monkeypatch):
    monkeypatch.delenv("JL_ALESP_DATABASE", raising=False)
    monkeypatch.setattr(publisher.result_cache, "reader_version", lambda: "fixture-reader")
    archive = tmp_path / "sources"
    archive.mkdir()
    with sqlite3.connect(archive / "acquisition.sqlite") as db:
        db.execute("CREATE TABLE acts(id,listing,state,url,sha,fetched)")
        db.execute("INSERT INTO acts VALUES('1','{}','pending',NULL,NULL,NULL)")
    inventory = archive / "inventory.jsonl"
    inventory.write_text(json.dumps({"id_norma":"1", "availability":"metadata_only"}) + "\n")
    output, work = tmp_path / "editions", tmp_path / "work"
    publisher.watch(archive, inventory, output, work, 60, True)
    published = (output / "current").resolve()
    receipt = json.loads((published / "coverage.json").read_text())
    assert receipt["reader_version"] == "fixture-reader"
    assert receipt["inventory"] == 1 and receipt["counts"] == {"pending":1}
    assert receipt["output_sha256"] == publisher.digest(published / "sp_estadual.jsonl")
    assert not (work / "pending.sqlite").exists()
    assert json.loads((published / "sp_estadual.jsonl").read_text())["acquisition_status"] == "pending"


def test_interrupted_generation_keeps_its_frozen_source_until_publication(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    live = tmp_path / "live.sqlite"
    with sqlite3.connect(live) as db:
        db.execute("CREATE TABLE evidence(id)")
        db.execute("INSERT INTO evidence VALUES(1)")
    frozen = publisher.frozen_ledger(live, work)
    with sqlite3.connect(live) as db:
        db.execute("INSERT INTO evidence VALUES(2)")
    with sqlite3.connect(publisher.frozen_ledger(live, work)) as original:
        assert original.execute("SELECT id FROM evidence").fetchall() == [(1,)]
    assert frozen.exists()


def test_inventory_label_without_text_or_provenance_is_not_verified(tmp_path):
    from overlay.ingest.parsers.sp_estadual.normalize import recover
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE acts(id,listing,state,url,sha,fetched)")
        doc, status = recover(db, tmp_path, {"id_norma":"1","availability":"full_text","text":""}, has_assets=False)
    assert status == "absent_from_listing"
    assert doc["availability"] == "metadata_only"


def test_existing_user_output_survives_publication(tmp_path, monkeypatch):
    monkeypatch.delenv("JL_ALESP_DATABASE", raising=False)
    with sqlite3.connect(tmp_path / "acquisition.sqlite") as db:
        db.execute("CREATE TABLE acts(id,listing,state,url,sha,fetched)")
        db.execute("INSERT INTO acts VALUES('1','{}','pending',NULL,NULL,NULL)")
    inventory = tmp_path / "original.jsonl"
    inventory.write_text('{"id_norma":"1"}\n')
    work, output = tmp_path/"work", tmp_path/"output"
    work.mkdir()
    output.mkdir()
    (output/"current").write_text("owner data")
    import pytest
    with pytest.raises(FileExistsError):
        publisher.publish(tmp_path, inventory, output, work)
    assert (output/"current").read_text() == "owner data"


def test_mounted_archive_must_match_ledger_identity(tmp_path):
    from overlay.ingest.parsers.sp_estadual.worker import bind
    import pytest
    first, second, ledger = (tmp_path / name for name in ("first","second","ledger"))
    for directory in (first, second, ledger):
        directory.mkdir()
    bind(first, ledger)
    bind(first, ledger)
    with pytest.raises(ValueError, match="another source archive"):
        bind(second, ledger)
    assert not (second / ".alesp-archive-id").exists()
