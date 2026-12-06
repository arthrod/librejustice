import json
from pathlib import Path

from overlay.ingest.core.runner import run_ingest
from overlay.native.export import native_document


def test_all_2024_sef_originals_replay_through_store_and_native(tmp_path):
    code, report = run_ingest(source_id="mg_estadual", store_dir=tmp_path)
    assert code == 0, report["errors"]
    assert (report["inventory_count"], report["index_count"], report["full_text"]) == (22, 22, 22)
    registry_path = Path(__file__).resolve().parents[4] / "manifests/state-sources.json"
    state = next(row for row in json.loads(registry_path.read_bytes()) if row["uf"] == "MG")
    coverage = state["verified_ingest"]
    assert state["count"] is None
    assert coverage["partial_inventory_count"] == report["inventory_count"]
    for field in ("full_text", "metadata_only", "failed"):
        assert coverage[field] == report[field]
    store = tmp_path / "mg_estadual.jsonl"
    rows = {row["number"]: row for line in store.read_text().splitlines() if (row := json.loads(line))}
    assert "2024 SEF tax-law directory" in report["inventory_scope"]
    assert len(rows) == 22
    assert "consórcios microrregionais" in rows["24398"]["articles"][2]["text"]
    fem = rows["24471"]
    assert fem["commencement_date"] == fem["publication_date"] == "2023-09-30"
    assert "após decorridos noventa dias" in fem["articles"][-1]["text"]
    assert "primeiro emplacamento" in rows["25716"]["articles"][1]["text"]
    assert len(rows["25716"]["articles"]) == 4
    assert "noventa dias" in rows["23589"]["articles"][0]["text"]
    assert rows["23589"]["commencement_date"] == "2020-03-10"
    refunds = rows["23858"]
    assert refunds.get("commencement_date") != refunds["publication_date"]
    assert "noventa dias" in refunds["articles"][-1]["text"]
    assert "menor valor" in rows["24029"]["articles"][1]["text"]
    itcd = rows["23840"]
    assert itcd["commencement_date"] == itcd["publication_date"] == "2021-07-29"
    assert "cento e oitenta dias" in itcd["articles"][-1]["text"]
    assert "critérios" in itcd["articles"][0]["text"]
    sports = rows["24215"]
    assert len(sports["articles"]) == 2
    assert "BA/BTE | 1,0" in native_document(sports)["articles"][-1]["versions"][0]["texte"]
    assert rows["23653"].get("commencement_date") != rows["23653"]["publication_date"]
    assert "Anvisa" in rows["23954"]["articles"][0]["text"]
    assert all(d["commencement_date"] == d["publication_date"] for d in rows.values() if d["date"].startswith("2024"))
    assert len(rows["24756"]["articles"]) == 25
    assert len(rows["24987"]["articles"]) == 2
    assert "Art. 27" in rows["24987"]["articles"][0]["text"]
    annex = rows["25125"]
    assert len(annex["articles"]) == 21 and "ANEXO" not in annex["articles"][-1]["text"]
    assert annex["text"].endswith("454,87 | 143,04 | 597,91")
    assert "597,91" in native_document(annex)["articles"][-1]["versions"][0]["texte"]
    assert all(d["status"] == "unknown" for d in rows.values())
    before = store.read_bytes()
    annual = Path(__file__).resolve().parents[4] / "fixtures/raw/mg_estadual/sef_2024_tax_laws.html.gz"
    code, report = run_ingest(source_id="mg_estadual", store_dir=tmp_path, raw_input=annual)
    assert (code, report["duplicate"]) == (0, 9) and store.read_bytes() == before
