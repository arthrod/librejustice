import gzip
import hashlib
import json
from pathlib import Path

from overlay.ingest.core import run_ingest
from overlay.ingest.parsers.sapl.inventory import page_url


FROZEN = Path(__file__).resolve().parents[4] / "inventories/sapl/ro"


def capture(root, *, pages=2, final=True, first_row=0):
    root.mkdir()
    rows = json.loads(gzip.decompress((FROZEN / "1.json.gz").read_bytes()))["results"]
    hashes = {}
    for page in range(1, pages + 1):
        payload = {"pagination": dict(page=page, total_entries=2, total_pages=2,
                                      start_index=page, end_index=page,
                                      links=dict(previous=page_url("ro", 1) if page == 2 else None,
                                                 next=page_url("ro", 2) if page == 1 else None)),
                   "results": [rows[first_row + page - 1]]}
        raw = json.dumps(payload).encode()
        hashes[str(page)] = hashlib.sha256(raw).hexdigest()
        (root / f"{page}.json").write_bytes(raw)
    if final:
        (root / "manifest.json").write_text(json.dumps({
            "uf": "ro", "first_url": page_url("ro", 1), "count": 2,
            "pages": 2, "sha256": hashes,
        }))
    return root


def test_generations_keep_exact_rows_and_preserve_complete_on_partial(tmp_path):
    store = tmp_path / "store"
    def run(raw):
        code, report = run_ingest(source_id="ro_estadual", raw_input=raw, store_dir=store)
        assert code == 0, report["errors"]
        return report
    complete = run(capture(tmp_path / "complete"))
    path = store / "ro_estadual.jsonl"
    original = path.read_bytes()
    receipt_path = store / "reports/ro_estadual.json"
    receipt = receipt_path.read_bytes()
    partial = run(capture(tmp_path / "partial", pages=1, final=False))
    assert complete["status"] == "ok" and complete["inventory"]["page_sequence_complete"]
    assert partial["status"] == "partial"
    assert partial["inventory_count"] == partial["metadata_only"] == 1
    assert partial["index_count"] == 2 and partial["coverage_ratio"] == 0.5
    assert not partial["inventory"]["page_sequence_complete"]
    assert path.read_bytes() == original and receipt_path.read_bytes() == receipt
    assert len(Path(partial["store_path"]).read_bytes().splitlines()) == 1
    newer = run(capture(tmp_path / "newer", first_row=2))
    assert newer["store_count"] == 2
    old_ids = {json.loads(line)["id"] for line in original.splitlines()}
    assert not old_ids.intersection(json.loads(line)["id"] for line in path.read_bytes().splitlines())


def test_complete_pages_without_final_manifest_stay_partial(tmp_path):
    code, report = run_ingest(source_id="ro_estadual", raw_input=capture(tmp_path / "raw", final=False),
                              store_dir=tmp_path / "store")
    assert code == 0, report["errors"]
    assert report["inventory"]["page_sequence_complete"]
    assert report["status"] == "partial"
    assert not (tmp_path / "store/ro_estadual.jsonl").exists()


def test_resume_rechecks_generation_and_preserves_complete_on_error(tmp_path):
    import pytest

    store = tmp_path / "store"
    options = dict(source_id="ro_estadual", store_dir=store, batch_size=1)
    first = capture(tmp_path / "first")
    newer = capture(tmp_path / "newer", first_row=2)
    code, _ = run_ingest(**options, raw_input=first)
    assert code == 0
    receipt = store / "reports/ro_estadual.json"
    original = receipt.read_bytes()

    def interrupt(batch, checkpoint):
        assert checkpoint["committed_count"] == batch == 1
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_ingest(**options, raw_input=newer, on_batch_commit=interrupt)
    assert receipt.read_bytes() == original
    code, report = run_ingest(**options, raw_input=first, resume=True)
    assert code == 1 and "Checkpoint mismatch" in str(report["errors"])
    assert receipt.read_bytes() == original
    code, resumed = run_ingest(**options, raw_input=newer, resume=True)
    assert code == 0 and resumed["store_count"] == resumed["inventory_count"] == 2
    rebuilt = tmp_path / "rebuilt"
    code, _ = run_ingest(source_id="ro_estadual", raw_input=newer, store_dir=rebuilt)
    assert code == 0
    assert (store / "ro_estadual.jsonl").read_bytes() == (rebuilt / "ro_estadual.jsonl").read_bytes()


def test_checkpoint_cannot_supply_forged_publisher_field(tmp_path):
    import pytest

    store = tmp_path / "store"
    options = dict(source_id="ro_estadual", raw_input=capture(tmp_path / "raw"),
                   store_dir=store, batch_size=1)

    def interrupt(batch, checkpoint):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_ingest(**options, on_batch_commit=interrupt)
    batch, = (store / ".checkpoints").glob("*.batch.json")
    payload = json.loads(batch.read_bytes())
    payload["committed_docs"][0]["publisher_record"]["ementa"] = "FORGED from checkpoint"
    batch.write_text(json.dumps(payload))
    code, report = run_ingest(**options, resume=True)
    if code == 0:
        assert "FORGED from checkpoint" not in Path(report["store_path"]).read_text()
    else:
        assert not (store / "ro_estadual.jsonl").exists()


def test_inventory_with_only_exclusions_publishes_empty_store(tmp_path, monkeypatch):
    from overlay.ingest.parsers.sapl import parser

    monkeypatch.setattr(parser, "is_bill", lambda row: True)
    code, report = run_ingest(source_id="ro_estadual", raw_input=capture(tmp_path / "raw"),
                              store_dir=tmp_path / "store")
    assert code == 0, report["errors"]
    assert report["inventory_count"] == 0 and len(report["inventory"]["excluded"]) == 2
    assert Path(report["store_path"]).read_bytes() == b""


def test_snapshot_invalid_record_cannot_publish_even_with_permissive_threshold(tmp_path, monkeypatch):
    import yaml
    from overlay.ingest.parsers.sapl import parser

    manifest = yaml.safe_load((FROZEN.parents[2] / "manifests/ro_estadual.yaml").read_text())
    manifest["invalid_ratio_threshold"] = 1
    manifest_path = tmp_path / "manifest.yaml"
    manifest_path.write_text(yaml.safe_dump(manifest))
    options = dict(manifest_path=manifest_path, raw_input=capture(tmp_path / "raw"),
                   store_dir=tmp_path / "store")
    code, original = run_ingest(**options)
    assert code == 0, original["errors"]
    path = Path(original["store_path"])
    before = path.read_bytes()
    normalize = parser.normalize_record

    def invalid_first_row(uf, row, *args, **kwargs):
        if row["id"] == first_id:
            return {}
        return normalize(uf, row, *args, **kwargs)

    first_id = json.loads((options["raw_input"] / "1.json").read_bytes())["results"][0]["id"]
    monkeypatch.setattr(parser, "normalize_record", invalid_first_row)
    code, failed = run_ingest(**options)
    assert code == 1 and failed["failed"] == 1
    assert path.read_bytes() == before


def test_snapshot_report_write_failure_preserves_both_public_files(tmp_path, monkeypatch):
    import pytest
    from overlay.ingest.core.store import JsonlStore

    store = tmp_path / "store"
    first = capture(tmp_path / "first")
    second = capture(tmp_path / "second", first_row=2)
    options = dict(source_id="ro_estadual", store_dir=store)
    assert run_ingest(raw_input=first, **options)[0] == 0
    files = (store / "ro_estadual.jsonl", store / "reports/ro_estadual.json")
    before = [path.read_bytes() for path in files]
    with monkeypatch.context() as patch:
        def fail_report(self, report):
            raise OSError("injected report write failure")
        patch.setattr(JsonlStore, "save_report", fail_report)
        with pytest.raises(OSError, match="injected"):
            run_ingest(raw_input=second, **options)
    assert [path.read_bytes() for path in files] == before

    # Migrate the two regular files an older install would already have.
    for path, content in zip(files, before):
        path.unlink()
        path.write_bytes(content)
    assert run_ingest(raw_input=second, **options)[0] == 0
    assert all(path.is_symlink() for path in files)
    for raw in [first, second, first]:
        assert run_ingest(raw_input=raw, **options)[0] == 0
    assert files[0].read_bytes() == before[0]
    assert len(list((store / ".snapshots/ro_estadual").glob("generation-*"))) <= 2
