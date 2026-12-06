import yaml
from overlay.ingest.core.runner import REPO_ROOT
from overlay.ingest.parsers.rj_estadual.coverage import reconcile


def test_complete_bucket_accounting_for_partial_publisher_snapshot():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_text())
    result = reconcile(REPO_ROOT / "overlay/inventories/rj_estadual/ordinary-index",
                       REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975", manifest, pages=16)
    assert result["inventory_count"] == sum(result["buckets"].values()) == 225
    assert result["buckets"]["full_text"] >= 4 and result["buckets"]["failed"] >= 1
    assert result["next_publisher_offset"] == 225
    assert result["records"]["99c5dfbca0b119d383257e68007a0959"]["bucket"] == "failed"
    assert result["records"]["f63f8ef885b7ba54032565ca0080435c"]["bucket"] == "full_text"
    reasons = result["metadata_only_reasons"]
    assert reasons["missing_detailed_budget_annexes"] == 3
    assert reasons["missing_career_positions_annex"] == 1
    assert sum(reasons.values()) == result["buckets"]["metadata_only"]
    failure, = result["failed_records"]
    assert failure["publisher_id"] == "99c5dfbca0b119d383257e68007a0959"
    assert failure["source_url"].endswith(f'{failure["publisher_id"]}?OpenDocument')
    assert failure["number"] == "0" and failure["year"] is None
    assert failure["reason"] == "missing ALERJ document identity"


def test_extended_catalogue_matches_reader_and_its_archived_report():
    import json
    archive = REPO_ROOT / "overlay/inventories/rj_estadual/ordinary-index-extended"
    registry = json.loads((REPO_ROOT / "overlay/manifests/state-sources.json").read_bytes())
    reader = next(unit["verified_ingest"] for unit in registry if unit["uf"] == "RJ")
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/rj_estadual.yaml").read_bytes())
    pages = len(list((archive / "receipts").glob("*.json")))
    report = reconcile(archive, REPO_ROOT / "overlay/fixtures/raw/rj_estadual/1975", manifest, pages)
    records = report.pop("records")
    original = records["f685e7fff40f410d832571d3006306af"]
    assert (original["number"], original["year"], original["bucket"]) == ("4826", 2006, "full_text")
    assert original["act_sha256"] == manifest["index_count_query"]["additional_captures"][0]["sha256"]
    assert report == json.loads((REPO_ROOT / reader["catalog_report"]).read_bytes())
    assert reader["partial_inventory_count"] == report["inventory_count"]
    assert all(reader[k] == v for k, v in report["buckets"].items())
