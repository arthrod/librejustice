"""Replay the six northeastern survey acts and reject damaged or swapped evidence."""
from hashlib import sha256
import json

import pytest

from overlay.ingest.core.runner import MANIFESTS_DIR, REPO_ROOT, run_ingest


@pytest.mark.parametrize("uf", ["ma", "pb", "pe", "pi", "rn", "se"])
def test_surveyed_act_and_failed_replacements(uf, tmp_path):
    samples = {
        row["uf"].lower(): row["sample"]
        for row in json.loads((MANIFESTS_DIR / "state-sources.json").read_bytes())
        if row.get("sample")
    }
    source = f"{uf}_estadual"
    kwargs = {"source_id": source, "store_dir": tmp_path}
    code, report = run_ingest(**kwargs)
    assert code == 0, report["errors"]
    assert report["inventory_count"] == report["valid"] == report["core_set_present"] == 1
    assert report["coverage_ratio"] is None
    stored = tmp_path / f"{source}.jsonl"
    before = stored.read_bytes()
    raw = (REPO_ROOT / samples[uf]["path"]).read_bytes()
    doc = json.loads(before)
    sample = samples[uf]
    assert doc["status"] == "unknown"
    assert doc["publication_date"] == sample["published_on"]
    assert doc["source_url"] == sample["url"]
    assert doc["capture"]["sha256"] == sample["sha256"] == sha256(raw).hexdigest()
    assert doc["capture"]["retrieved_at"] == doc["fetched_at"] == sample["fetched_at"]
    if uf != "pb":
        assert doc["facsimile"]["capture_path"] == sample["path"]
    counts = {"ma": 10, "pb": 5, "pe": 0, "pi": 5, "rn": 2, "se": 0}
    count = counts[uf]
    assert report["full_text"] == int(count > 0)
    assert report["metadata_only"] == int(count == 0)
    assert [a["number"] for a in doc["articles"]] == [str(i) for i in range(1, count + 1)]
    assert bool(doc["text"]) == bool(count)
    check_publication_details(uf, doc)
    other_uf = {"rn": "ma", "pb": "ba"}.get(uf, "rn")
    for wrong in (raw[:-64], REPO_ROOT / samples[other_uf]["path"]):
        code, report = run_ingest(**kwargs, raw_input=wrong)
        assert code != 0
        assert report["full_text"] == report["metadata_only"] == 0
        assert stored.read_bytes() == before


def check_publication_details(uf, doc):
    if uf == "ma":
        assert "§ 6º As medidas" in doc["articles"][0]["text"]
        assert doc["articles"][-1]["text"].endswith("data de sua publicação.")
        assert "Deputada IRACEMA VALE\nPresidente" in doc["text"]
        assert doc["text"].endswith("DENOMINAÇÃO SIMBOLOGIA QTD\nSecretário-Chefe - 01\nSecretário Adjunto ISOLADO 01\nTOTAL 02")
    elif uf == "pb":
        assert "§ 2º-B Verificado" in doc["articles"][1]["text"]
        assert "Lei nº 12.029" in doc["articles"][3]["text"]
        assert doc["articles"][-1]["text"].endswith("data de sua publicação.")
        assert doc["text"].endswith("ADRIANO GALDINO\nPRESIDENTE")
    elif uf == "pe":
        assert doc["consolidated"] and doc["capture"]["role"] == "consolidated_text"
        assert "11.903/2000" in doc["metadata_only_reason"]
        assert doc["facsimile"]["article_page_start"] == 7
        assert doc["facsimile"]["article_page_end"] == doc["facsimile"]["pages"] == 43
    elif uf == "pi":
        assert "RAFAEL TAJRA FONTELES" in doc["text"]
        assert doc["text"].endswith("Secretário de Governo")
        assert "XI - Gratificação de Desempenho Especial" in doc["articles"][2]["text"]
        assert doc["articles"][4]["text"].endswith("janeiro de 2025.")
        assert "00002.011795/2024-47 / pg." not in doc["text"]
    elif uf == "rn":
        assert doc["text"].endswith("FÁTIMA BEZERRA\nGovernadora")
        assert doc["articles"][-1]["text"].endswith("data de sua publicação.")
        assert "APROFAM" in doc["articles"][0]["text"]
        assert "11.209.677/0001-50" in doc["articles"][0]["text"]
        assert "Mossoró, neste Estado." in doc["articles"][0]["text"]
    elif uf == "se":
        assert "scan" in doc["metadata_only_reason"]
        assert doc["facsimile"]["pages"] == 1
        assert "27607, p. 3" in doc["facsimile"]["locator"]
        assert "8.173" in doc["facsimile"]["heading"]
