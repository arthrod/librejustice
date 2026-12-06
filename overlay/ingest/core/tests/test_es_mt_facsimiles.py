"""State ingestion of the Espírito Santo fee schedule and Mato Grosso fishing amendment."""
import json
from pathlib import Path

import pytest

from overlay.ingest.core.__main__ import main


@pytest.mark.parametrize(("uf", "date", "publication"), [
    ("es", "2025-12-29", "2025-12-30"),
    ("mt", "2024-03-01", "2024-03-01"),
])
def test_published_amending_act(uf, date, publication, tmp_path, capsys):
    source = f"{uf}_estadual"
    assert main(["--source", source, "--store-dir", str(tmp_path)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["inventory_count"] == report["core_set_present"] == report["valid"] == 1
    assert report["coverage_ratio"] != 1
    doc = json.loads((tmp_path / f"{source}.jsonl").read_text())
    assert (doc["date"], doc["publication_date"]) == (date, publication)
    assert doc["status"] == "unknown" and doc["consolidated"] is False
    if uf == "es":
        assert doc["number"] == "12722"
        assert doc["availability"] == "metadata_only"
        assert doc["text"] == "" and doc["articles"] == []
        assert "Tabela IV" in doc["metadata_only_reason"]
        assert doc["facsimile"]["pages"] == 7
    else:
        assert doc["number"] == "12434"
        assert doc["availability"] == "full_text"
        articles = doc["articles"]
        assert [a["number"] for a in articles] == list("123456")
        for a, target in zip(articles, ["19-A", "19-B", "19-C", "19-D", "17"]):
            assert "art. " + target in a["text"]
        assert "Pseudoplatystoma sp." in articles[1]["text"]
        assert "XII - Tucunaré" in articles[1]["text"]
        assert all(s not in doc["text"] for s in ("Página 3", "IOMAT", "12.433", "12.435"))
        assert doc["facsimile"]["article_page_start"] == 2
        assert doc["facsimile"]["article_page_end"] == 3
        assert doc["facsimile"]["source_url"].endswith("/17793")
        assert doc["source_url"].endswith("/769594")


def test_mt_rejects_corrupted_supporting_gazette(tmp_path, monkeypatch):
    args = ["--source", "mt_estadual", "--store-dir", str(tmp_path)]
    assert main(args) == 0
    output = tmp_path / "mt_estadual.jsonl"
    before = output.read_bytes()
    read_bytes = Path.read_bytes

    def damage_gazette(path):
        data = read_bytes(path)
        return data[:-64] if path.name == "do-28693-extra.pdf" else data

    monkeypatch.setattr(Path, "read_bytes", damage_gazette)
    assert main(args) != 0
    assert output.read_bytes() == before
