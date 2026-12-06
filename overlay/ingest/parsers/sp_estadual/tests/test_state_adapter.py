"""Exercise the state interface on the captured assembly inventory and full text."""
from pathlib import Path

import yaml

from overlay.ingest.parsers import sp_estadual

OVERLAY = Path(__file__).resolve().parents[4]
RAW = OVERLAY / "fixtures/raw/sp_estadual"


def test_state_contract_replays_the_publisher_inventory_and_article(monkeypatch):
    manifest = yaml.safe_load((OVERLAY / "manifests/sp_estadual.yaml").read_text())
    xml = (RAW / "alesp_normas_excerpt.xml").read_bytes()
    assert hasattr(sp_estadual, "StateAdapter")
    adapter = sp_estadual.StateAdapter(manifest, inventory_bytes=xml)
    indexed = list(adapter.inventory().documents)
    assert indexed == list(sp_estadual.parse_inventory(xml, manifest).documents)
    act = next(row for row in indexed if row["id_norma"] == "2035")
    body = (RAW / "lc944_2003.html").read_bytes()
    monkeypatch.setattr(sp_estadual.alesp, "_fetch_cached_or_remote", lambda *a, **kw: body)
    capture = adapter.fetch(act)
    doc = adapter.parse(capture)
    assert capture.content == body
    assert doc["capture"]["sha256"] == capture.sha256
    assert (doc["id"], doc["status"]) == (act["id"], adapter.status(act))
    assert doc["availability"] == "full_text"
    assert doc["publication_date"] == act["publication_date"]
