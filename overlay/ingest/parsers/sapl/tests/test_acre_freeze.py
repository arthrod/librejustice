from pathlib import Path

from overlay.ingest.parsers.sapl.inventory import inspect


def test_complete_acre_inventory_reconciles_publisher_ids_and_tiers():
    root = Path(__file__).resolve().parents[4] / "inventories/sapl/ac"
    report, rows = inspect("ac", root)
    assert report["errors"] == []
    assert report["status"] == "complete"
    assert report["total_pages"] == 38
    assert len(rows) == report["total_entries"] == 3736
    assert report["by_tier"] == {"A": 2366, "B": 0, "C": 1370}


def test_acre_reader_coverage_matches_published_inventory_and_normal_import(tmp_path):
    import json
    from overlay.ingest.core.runner import MANIFESTS_DIR, run_ingest

    registry = json.loads((MANIFESTS_DIR / "state-sources.json").read_bytes())
    acre = next(entry for entry in registry if entry["uf"] == "AC")
    code, report = run_ingest(manifest_path=MANIFESTS_DIR / "ac_estadual.yaml", store_dir=tmp_path)
    assert code == 0
    shown = acre["verified_ingest"]
    for key in ("full_text", "metadata_only", "failed"):
        assert shown[key] == report[key]
    assert shown["partial_inventory_count"] == report["inventory_count"] == acre["count"] - 1
