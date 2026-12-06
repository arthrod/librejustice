import gzip
import json

import yaml

from overlay.ingest.constitutions import INVENTORY
from overlay.ingest.parsers.sp_estadual import parse_inventory


def test_compressed_alesp_index_hydrates_only_matching_publisher_records(tmp_path, monkeypatch):
    from overlay.ingest.core import run_ingest
    from overlay.ingest.parsers.sp_estadual import alesp
    from overlay.ingest.parsers.sp_estadual.constitutions import with_constitution
    from overlay.native.export import export

    def unexpected_request(*args, **kwargs):
        raise AssertionError("Frozen constitutional replay attempted a publisher request")

    monkeypatch.setattr(alesp, "_fetch_cached_or_remote", unexpected_request)
    manifest = yaml.safe_load((INVENTORY.parents[1] / "manifests/sp_estadual.yaml").read_text())
    receipts = [json.loads(p.read_text()) for p in sorted((INVENTORY / "SP").rglob("receipt.json"))]
    unrelated = "<norma><data>2020-01-01</data><idNorma>12345</idNorma><numero>9</numero><idTipo>9</idTipo></norma>"
    raw = ("<normas>" + unrelated + "".join(r["inventory_record_xml"] for r in receipts) + "</normas>").encode()
    path = tmp_path / "normas.xml.gz"
    path.write_bytes(gzip.compress(raw))
    expected = {d["id_norma"]: d["id"] for d in parse_inventory(raw, manifest).documents}
    result = parse_inventory(path, manifest)
    docs = list(result.documents)
    assert result.inventory_count == result.index_count == len(docs) == 3
    assert {d["id_norma"]: d["id"] for d in docs} == expected
    assert docs[0]["availability"] == "metadata_only"
    code, report = run_ingest(source_id="sp_estadual", raw_input=path, store_dir=tmp_path / "store")
    assert code == 0, report["errors"]
    assert report["inventory_count"] == report["index_count"] == report["store_count"] == 3
    assert export([tmp_path / "store/sp_estadual.jsonl"], tmp_path / "native") == {
        "sp_estadual/full_text": 2, "sp_estadual/metadata_only": 1,
    }
    for doc, receipt in zip(docs[1:], receipts, strict=True):
        assert doc["status"] == receipt["legal_status"]
        assert doc["edition_evidence"]["source_sha256"] == doc["capture"]["sha256"] == receipt["source_sha256"]
        sections = {(a["section"], a["number"]): a["text"] for a in doc["articles"]}
        assert ("main", "1") in sections and ("transitional", "1") in sections
        assert "PREÂMBULO" in doc["text"] and "Sala das Sessões" in doc["text"]
        main, adct = (152, 19) if receipt["id_norma"] == "201948" else (297, 62)
        for name, last in [("main", main), ("transitional", adct)]:
            assert {k for s, k in sections if s == name and k.isdecimal()} == set(map(str, range(1, last + 1)))
        if receipt["id_norma"] == "201948":
            assert "Texto riscado" in sections["main", "1"]
            assert ("main", "152") in sections and ("transitional", "19") in sections
            assert any(k.startswith("sem número") for s, k in sections if s == "transitional")
        else:
            assert ("main", "297") in sections and ("transitional", "62") in sections

    full = docs[1]
    prior_id = f"urn:jl:sp_estadual:constituicao:{full['date']};seq-alesp-{full['id_norma']}"
    assert with_constitution(dict(full, id=prior_id))["id"] == prior_id
    independently_versioned = dict(full, articles=[{"versions": [{"status": "superseded"}]}])
    assert with_constitution(independently_versioned)["articles"] == independently_versioned["articles"]
    newer = dict(full, capture=dict(full["capture"], sha256="a" * 64))
    assert with_constitution(newer) is newer
