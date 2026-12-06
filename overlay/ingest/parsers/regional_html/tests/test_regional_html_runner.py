"""Exercise pinned captures, replacements and replay through the normal runner."""

import gzip
import json

import pytest
import yaml

from overlay.ingest.core.runner import MANIFESTS_DIR, REPO_ROOT, run_ingest


@pytest.mark.parametrize("uf", ["ap", "ba", "df", "mg", "ms", "sc"])
def test_pinned_replay_and_failed_replacement(uf, tmp_path):
    survey = json.loads((MANIFESTS_DIR / "state-sources.json").read_bytes())
    (sample,) = (row["sample"] for row in survey if row["uf"] == uf.upper())
    source = f"{uf}_estadual"
    capture = REPO_ROOT / sample["path"]
    code, report = run_ingest(source_id=source, store_dir=tmp_path,
                              raw_input=capture if uf == "mg" else None)
    assert code == 0, report["errors"]
    assert (
        report["inventory_count"],
        report["full_text"],
        report["core_set_present"],
    ) == (1, 1, 1)
    assert report["index_count"] is None and report["coverage_ratio"] is None
    stored = tmp_path / f"{source}.jsonl"
    before = stored.read_bytes()
    doc = json.loads(before)
    assert doc["capture"]["sha256"] == sample["sha256"]
    assert doc["source_url"] == sample["url"]
    assert doc["capture"]["retrieved_at"] == doc["fetched_at"] == sample["fetched_at"]
    assert doc["status"] == "unknown"

    code, report = run_ingest(source_id=source, store_dir=tmp_path, raw_input=capture)
    assert (code, report["duplicate"]) == (0, 1)
    raw = capture.read_bytes()
    if capture.suffix == ".gz":
        raw = gzip.decompress(raw)
    other = next(
        row["sample"]
        for row in survey
        if row["uf"] in {"AP", "DF"} and row["uf"] != uf.upper()
    )
    for replacement in (raw[: len(raw) // 2], REPO_ROOT / other["path"]):
        code, report = run_ingest(
            source_id=source, store_dir=tmp_path, raw_input=replacement
        )
        assert code == 1
        assert (report["inventory_count"], report["full_text"], report["failed"]) == (
            1,
            0,
            1,
        )
        assert report["failed_records"][0]["source_url"] == sample["url"]
        assert stored.read_bytes() == before


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("url", "https://example.org/unverified-law"),
        ("jurisdiction", "br.mg.estadual"),
        ("core_set", ["urn:jl:df_estadual:lei:2024-11-28;9999"]),
    ],
)
def test_refuses_misattributed_manifest(field, value, tmp_path):
    manifest = yaml.safe_load((MANIFESTS_DIR / "df_estadual.yaml").read_bytes())
    manifest[field] = value
    path = tmp_path / "manifest.yaml"
    path.write_text(yaml.safe_dump(manifest))
    code, report = run_ingest(manifest_path=path, store_dir=tmp_path)
    assert code == 1
    assert report["store_count"] == 0
    assert not (tmp_path / "df_estadual.jsonl").exists()
