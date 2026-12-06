"""Replay the collector's pinned page through the ordinary per-source ingest path."""
import gzip
import json
from pathlib import Path

from overlay.ingest.core import run_ingest


OVERLAY = Path(__file__).resolve().parents[4]
PAGE = OVERLAY / "fixtures/raw/ro_estadual_e1/sapl-page-24.json"
PROOF = OVERLAY / "verification/ro_publication.json"


def test_partial_ro_replay_preserves_one_published_original(tmp_path):
    raw = tmp_path / "capture"
    raw.mkdir()
    page = raw / "24.json"
    page.write_bytes(PAGE.read_bytes())
    store = tmp_path / "store"
    store.mkdir()
    acre = store / "ac_estadual.jsonl"
    acre.write_bytes(b'{"id":"unrelated-source"}\n')

    def ingest():
        code, report = run_ingest(source_id="ro_estadual", raw_input=raw, store_dir=store)
        assert code == 0, report["errors"]
        assert report["status"] == "partial"
        assert report["index_count"] == 12506
        assert not (store / "ro_estadual.jsonl").exists()
        assert acre.read_bytes() == b'{"id":"unrelated-source"}\n'
        return report, Path(report["store_path"]).read_bytes()

    report, original = ingest()
    assert report["inventory"]["unique_ids"] == report["inventory_count"] == 100
    assert (report["full_text"], report["metadata_only"], report["failed"]) == (1, 99, 0)
    docs = [json.loads(line) for line in original.splitlines()]
    law, = [doc for doc in docs if doc["availability"] == "full_text"]
    proof = json.loads(PROOF.read_bytes())
    gazette = proof["sources"]["gazette"]
    assert law["id"] == "urn:jl:ro_estadual:sapl:12085"
    assert law["record_url"] == "https://sapl.al.ro.leg.br/norma/12085"
    assert law["source_url"] == gazette["url"]
    assert law["publication_source"] == gazette["url"] + "#page=1"
    assert law["date_source"] == law["capture"]["role"] == "original_text"
    assert law["capture"]["sha256"] == gazette["sha256"]
    assert law["inventory_page"]["sha256"] == proof["sources"]["sapl_page"]["sha256"]
    assert law["publication_date"] == law["commencement_date"] == "2024-06-04"
    assert law["status"] == "unknown"
    assert law["text"] == proof["act_text"]
    assert [article["number"] for article in law["articles"]] == ["1", "2", "3"]
    for article, pinned in zip(law["articles"], proof["articles"], strict=True):
        assert pinned["text"] in " ".join(article["text"].split())
    assert all("commencement_date" not in doc and not doc["articles"]
               for doc in docs if doc["id"] != law["id"])

    # Replace the partial generation, then replay the original without duplicating rows.
    page.unlink()
    frozen = OVERLAY / "inventories/sapl/ro"
    first = raw / "1.json"
    first.write_bytes(gzip.decompress((frozen / "1.json.gz").read_bytes()))
    changed, replacement = ingest()
    assert changed["full_text"] == 0 and replacement != original
    first.unlink()
    page.write_bytes(PAGE.read_bytes())
    assert ingest()[1] == original


def test_conflicting_specimen_cannot_replace_verified_partial_store(tmp_path):
    raw = tmp_path / "capture"
    raw.mkdir()
    page = raw / "24.json"
    page.write_bytes(PAGE.read_bytes())
    options = dict(source_id="ro_estadual", raw_input=raw, store_dir=tmp_path / "store")
    code, report = run_ingest(**options)
    assert code == 0, report["errors"]
    output = Path(report["store_path"])
    original = output.read_bytes()
    for changed in (
        {"id": 999999, "link_detail_backend": "/norma/999999"},
        {"veiculo_publicacao": "D.O.E nº 101"},
        {"__str__": "Projeto de Lei nº 1.233, de 04 de junho de 2024"},
        {"metadata": {"anexos": [{"url": "/arquivo/anexo.pdf"}]}},
    ):
        capture = json.loads(PAGE.read_bytes())
        specimen = next(row for row in capture["results"] if row["id"] == 12085)
        specimen.update(changed)
        page.write_text(json.dumps(capture))
        code, report = run_ingest(**options)
        assert code == 1, changed
        assert report["errors"]
        assert output.read_bytes() == original
