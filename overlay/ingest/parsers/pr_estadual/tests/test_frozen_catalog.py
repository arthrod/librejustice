import yaml

from overlay.ingest.core.runner import REPO_ROOT, resolve_parser


def test_frozen_catalog_counts_every_distinct_publisher_record():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/pr_estadual.yaml").read_text())
    archive = REPO_ROOT / "overlay/fixtures/raw/pr_estadual/annual_ordinary_1968_2026.tar.gz"
    result = resolve_parser("pr_estadual").parse_inventory(archive, manifest)
    docs = list(result.documents)
    assert result.index_count == result.inventory_count == 17724
    assert len({d["id"] for d in docs}) == len(docs)
    assert len(docs) + len(result.failures) == 17724
    full = [d for d in docs if d["availability"] == "full_text"]
    assert [d["number"] for d in full] == ["22058"]
    assert any(f.id == "258039" and "conflict" in f.error for f in result.failures)
    law = next(d for d in docs if d["number"] == "5902")
    assert law["date"] == "1968-12-27" and law["publication_date"] == "1968-12-28"
    assert law["availability"] == "metadata_only" and not law["articles"] and not law["text"]
    assert law["capture"]["role"] == "inventory"


def test_publisher_duplicates_survive_without_overwriting_the_canonical_law():
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/pr_estadual.yaml").read_text())
    raw = REPO_ROOT / manifest["index_count_query"]["casa_civil_archive"]
    result = resolve_parser("pr_estadual").parse_inventory(raw, manifest)
    assert [f.id for f in result.failures] == ["258039"]
    duplicates = [d for d in result.documents if "publisher_law_reference" in d]
    assert len(duplicates) >= 403
    assert all(d["id"].startswith("urn:jl:pr_estadual:lei:") for d in duplicates)
    assert sum("REPUBLICADA" in d["title"] for d in result.documents) == 5
