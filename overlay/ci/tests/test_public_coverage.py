import gzip
import hashlib
import json

from overlay.ci import state_tier_coverage as coverage


def test_page_matches_inventory_and_serving_bytes(tmp_path):
    xml = b"<normas><norma><idNorma>11</idNorma><idTipo>9</idTipo></norma><norma><idNorma>12</idNorma><idTipo>9</idTipo></norma></normas>"
    (tmp_path / "normas.xml.gz").write_bytes(gzip.compress(xml))
    digest = hashlib.sha256(xml).hexdigest()
    (tmp_path / "summary.json").write_text(json.dumps({"sha256": digest, "inventory_count": 2}))
    store = tmp_path / "sp_estadual.jsonl"
    store.write_text(json.dumps({"id_norma": "11", "availability": "full_text", "text": "Artigo",
                                 "capture": {"role": "original_text", "sha256": "a" * 64},
                                 "source_url": "https://www.al.sp.gov.br/"}) + "\n")
    report = coverage.public_report(store, tmp_path)
    assert report["store_sha256"] == hashlib.sha256(store.read_bytes()).hexdigest()
    assert report["inventory_sha256"] == digest
    assert report["tiers"]["A"] == {"inventory": 2, "full_text": 1, "failed": 1,
                                    "metadata_only": 0, "reasons": {"missing_publisher_act": 1}}
    assert report["updated_at"]
    store.write_text("")
    newer = coverage.public_report(store, tmp_path)
    assert newer["store_sha256"] != report["store_sha256"]
    assert newer["tiers"]["A"]["full_text"] == 0
