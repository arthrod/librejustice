import json
from pathlib import Path

from overlay.ci.q1_fresh import Archive, run, target


def test_offline_replay_reports_missing_sides_and_never_counts_an_abstract(tmp_path):
    catalog = "https://www.al.sp.gov.br/norma/42"
    source = "https://www.al.sp.gov.br/repositorio/legislacao/lei/1998/example.html"
    metadata = dict(source_url=catalog, availability="metadata_only", text="Ementa",
                    official_body_capture={"url": source})
    row = dict(tier="A", id_norma="42", id_tipo="9", decade=1990, record=metadata)
    assert target(row) == source
    Archive(tmp_path).save("42-body", source, 404, {}, b"")
    other = {**row, "id_norma": "43", "record": {
        "source_url": "https://www.imprensaoficial.com.br/page", "availability": "full_text", "text": "Act"}}
    run([row, other], tmp_path, False)
    items = [json.loads(x) for x in (tmp_path / "results.jsonl").read_bytes().splitlines()]
    assert [(x["frozen_text_present"], x["reason"]) for x in items] == [
        (False, "http_404"), (True, "publisher_terms_individual_access")]
    tier = json.loads((tmp_path / "summary.json").read_text())["A"]
    assert tier["compared"] == 0 and tier["mismatch_fraction"] is None
    assert tier["missing_both"] == tier["missing_fresh_only"] == 1
    assert not tier["passed"]


def test_offline_replay_uses_archived_body_and_pinned_catalogue(tmp_path):
    from overlay.ci.q1_compare_text import canonical
    from hashlib import sha256

    url = "https://www.al.sp.gov.br/repositorio/legislacao/lei/1998/lei-10177-30.12.1998.html"
    body = (Path(__file__).resolve().parents[2] / "fixtures/raw/sp_estadual/eval-10177.html").read_bytes()
    doc = {"source_url": url, "availability": "full_text", "date": "1998-12-30",
           "doc_type": "lei", "id_norma": "7505", "number": "10177",
           "id": "urn:test:7505", "text": "Altered frozen wording for comparison."}
    row = {"id_norma": "7505", "tier": "A", "id_tipo": "9", "decade": 1990, "record": doc}
    Archive(tmp_path).save("7505", url, 200, {"Content-Type": "text/html"}, body)
    run([row], tmp_path, False, {"7505": {"number": "10177", "ementa": "Processo administrativo."}})
    item = json.loads((tmp_path / "results.jsonl").read_text())
    assert item["status"] == "mismatch"
    assert item["triage"]["frozen_context"] == doc["text"]
    fresh = (tmp_path / "texts/7505.txt").read_text()
    assert "Artigo 94" in fresh
    assert sha256(canonical(fresh).encode()).hexdigest() == item["fresh_normalized_sha256"]
