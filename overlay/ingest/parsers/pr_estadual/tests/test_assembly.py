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
