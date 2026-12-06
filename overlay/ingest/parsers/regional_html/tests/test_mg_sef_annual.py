import json
from pathlib import Path

from overlay.ingest.core.runner import run_ingest
from overlay.native.export import native_document


def test_all_2024_sef_originals_replay_through_store_and_native(tmp_path):
    code, report = run_ingest(source_id="mg_estadual", store_dir=tmp_path)
    assert code == 0, report["errors"]
    assert (report["inventory_count"], report["index_count"], report["full_text"]) == (9, 9, 9)
    store = tmp_path / "mg_estadual.jsonl"
    rows = {row["number"]: row for line in store.read_text().splitlines() if (row := json.loads(line))}
    assert "2024 SEF tax-law directory" in report["inventory_scope"]
    assert len(rows) == 9
    assert all(d["commencement_date"] == d["publication_date"] for d in rows.values())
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
