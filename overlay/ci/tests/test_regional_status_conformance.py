"""Offline E3 comparison between original gazette evidence and exported chronology."""
import json
from pathlib import Path

import pytest
import yaml

from overlay.ingest.core.tests.state_conformance import check_snapshot
from overlay.ingest.parsers.regional_facsimile import parser as pdf
from overlay.ingest.parsers import regional_html
from overlay.native.export import native_document

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("uf,parser,date,effects", [
    ("RS", pdf, "2018-04-17", "2018-01-01"),
    ("MG", regional_html, "2024-12-24", None),
])
def test_official_state_capture_status_replays_into_native_reader(uf, parser, date, effects):
    source = uf.lower() + "_estadual"
    manifest = yaml.safe_load((ROOT / f"overlay/manifests/{source}.yaml").read_text())
    sample = next(r["sample"] for r in json.loads((ROOT / "overlay/manifests/state-sources.json").read_text())
                  if r["uf"] == uf)
    uid, = manifest["core_set"]
    def replay():
        result = parser.parse_inventory(ROOT / sample["path"], manifest)
        return check_snapshot(result, full={uid: sample["sha256"]}, metadata=set(),
                              failed=set(), index_digest=None)[uid]
    doc = replay()
    assert replay() == doc
    assert doc["status"] == "unknown"
    assert doc["publication_date"] == doc["commencement_date"] == date
    assert doc.get("retroactive_effects_from") == effects
    native = native_document(doc)
    for article in native["articles"]:
        assert f"Início de vigência do ato: {date}." in article["nota"]
        if effects:
            assert f"Efeitos retroativos declarados pelo ato: {effects}." in article["nota"]
        assert article["versions"][-1]["status"] == "unknown"
