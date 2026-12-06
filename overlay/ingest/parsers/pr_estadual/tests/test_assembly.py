from pathlib import Path

import yaml
from overlay.ingest.core.runner import REPO_ROOT, resolve_parser


def test_normal_inventory_joins_unique_act_identities_and_preserves_each_source():
    m = yaml.safe_load((REPO_ROOT / "overlay/manifests/pr_estadual.yaml").read_text())
    r = resolve_parser("pr_estadual").parse_inventory(REPO_ROOT / "overlay/inventories/pr_estadual", m)
    docs = list(r.documents)
    assert len(docs) + len(r.failures) == r.inventory_count == r.index_count
    assert len({d["id"] for d in docs}) == len(docs)
    alep = sum("alep_evidence" in doc for doc in docs)
    assert alep + sum(str(f.id).startswith("alep-") for f in r.failures) == 25434
    assert sum("publisher_id" in d for d in docs) + 1 == 17724
    sample, = [d for d in docs if d["availability"] == "full_text"]
    assert sample["number"] == "22058" and sample["alep_evidence"]["publisher_id"] == 62177
    assert len([d for d in docs if d["doc_type"] == "emenda.constitucional"]) == 88
    assert any("outside" in f.error and str(f.id).startswith("alep-") for f in r.failures)


def test_verified_repeals_are_retained_when_authority_records_match():
    m = yaml.safe_load((REPO_ROOT / "overlay/manifests/pr_estadual.yaml").read_text())
    r = resolve_parser("pr_estadual").parse_inventory(REPO_ROOT / "overlay/inventories/pr_estadual", m)
    revoked = {d["number"]: d for d in r.documents if d["status"] == "revoked"}
    assert set(revoked) == {"14127", "4808"}
    assert "18.404" in revoked["14127"]["status_evidence"]["publisher_note"]
    for d in revoked.values():
        assert d["status_evidence"]["value"] == "Revogada" and d["status_evidence"]["sha256"] != d["capture"]["sha256"]
        assert "effective_to" not in d
    sample, = [d for d in r.documents if d["availability"] == "full_text"]
    assert sample["status"] == "unknown" and sample["status_lookup"]["result"] == "not_verified"


def test_casa_civil_act_date_wins_over_matching_alerp_publication_date():
    m = yaml.safe_load((REPO_ROOT / "overlay/manifests/pr_estadual.yaml").read_text())
    r = resolve_parser("pr_estadual").parse_inventory(REPO_ROOT / "overlay/inventories/pr_estadual", m)
    matched = [d for d in r.documents if d.get("publisher_id") == "10064" or
               d.get("alep_evidence", {}).get("publisher_id") == 31199]
    assert len(matched) == 1
    law = matched[0]
    assert (law["number"], law["date"], law["publication_date"]) == ("6239", "1971-11-04", "1971-11-09")
    assert law["alep_evidence"]["reported_date"] == "1971-11-09"
    assert law["alep_evidence"]["date_relationship"] == "matches_casa_civil_publication"
    assert all(d["id"].startswith("urn:jl:pr_estadual:") and d["date_basis"] == "alep_reported_date"
               for d in r.documents if "publisher_id" not in d)
