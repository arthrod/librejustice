"""Replay the E1 PDF captures through the same source entry point used by make ingest."""
import json
from pathlib import Path
import subprocess

import pytest
import yaml

from overlay.ingest.core.__main__ import main

ROOT = Path(__file__).resolve().parents[4]
SURVEY = {
    row["uf"].lower(): row
    for row in json.loads((ROOT / "overlay/manifests/state-sources.json").read_text())
}


@pytest.mark.parametrize(("uf", "last_article"), [
    ("al", 9), ("am", 8), ("ce", None), ("go", 2), ("pa", 8), ("rs", 2),
])
def test_frozen_sample_via_source_entry_point(uf, last_article, tmp_path, capsys):
    source = f"{uf}_estadual"
    sample = SURVEY[uf]["sample"]
    assert main(["--source", source, "--store-dir", str(tmp_path)]) == 0
    report = json.loads(capsys.readouterr().out)
    expected = {"al": 4068, "am": 15044}.get(uf, 1)
    assert report["inventory_count"] == report["valid"] == expected
    assert report["core_set_present"] == 1
    expected_full = 15 if uf == "am" else int(last_article is not None)
    assert report["full_text"] == expected_full
    assert report["metadata_only"] == expected - report["full_text"]
    assert (report["coverage_ratio"] == 1) == (uf in {"al", "am"})
    docs = map(json.loads, (tmp_path / f"{source}.jsonl").read_text().splitlines())
    doc, = [row for row in docs if row["capture"]["sha256"] == sample["sha256"]]
    assert doc["status"] == "unknown"
    assert doc["consolidated"] is False
    assert doc["capture"]["sha256"] == sample["sha256"]
    assert doc["capture"]["retrieved_at"] == sample["fetched_at"]
    assert doc["source_url"] == sample["url"]
    if last_article is None:
        assert doc["text"] == ""
        assert doc["articles"] == []
        assert doc["facsimile"]["capture_path"] == sample["path"]
        assert doc["facsimile"]["pages"] == 3
        assert doc["facsimile"]["source_url"] == sample["url"]
    else:
        assert [article["number"] for article in doc["articles"]] == [
            str(n) for n in range(1, last_article + 1)
        ]
        if uf == "al":
            assert "o sigilo das informações das partes envolvidas" in doc["articles"][1]["text"]
            assert "GABINETE DO GOVERNADOR" not in doc["articles"][1]["text"]
        if uf == "am":
            assert "policiais ou judiciais" in doc["articles"][3]["text"]
            assert "CEP 69.050-030" not in doc["text"]
        if uf == "go":
            assert "21.792" in doc["articles"][0]["text"]
            assert "Legislações Relacionadas" not in doc["text"]
        if uf == "pa":
            assert "prosseguindo-se na cobrança do débito remanescente" in doc["articles"][4]["text"]
        if uf == "rs":
            assert "15.150" not in doc["text"]
            assert "Assistência Técnica" in doc["articles"][0]["text"]
            assert "retroagindo" in doc["articles"][1]["text"]


@pytest.mark.parametrize(("uf", "other_uf"), [
    ("go", "al"), ("es", "mt"), ("mt", "rr"), ("rr", "to"), ("to", "es"),
])
@pytest.mark.parametrize("corruption", ["truncated", "other_act"])
def test_invalid_replay_preserves_published_act(uf, other_uf, corruption, tmp_path, capsys):
    source = f"{uf}_estadual"
    args = ["--source", source, "--store-dir", str(tmp_path)]
    assert main(args) == 0
    output = tmp_path / f"{source}.jsonl"
    before = output.read_bytes()
    capsys.readouterr()
    original = ROOT / SURVEY[uf]["sample"]["path"]
    if corruption == "truncated":
        raw = tmp_path / original.name
        raw.write_bytes(original.read_bytes()[:-64])
    else:
        raw = ROOT / SURVEY[other_uf]["sample"]["path"]
    assert main([*args, "--raw-input", str(raw)]) != 0
    errors = json.loads(capsys.readouterr().out)["errors"]
    assert any("frozen official sample" in error for error in errors)
    assert output.read_bytes() == before


def test_extractor_losing_interior_line_rejects_complete_pdf(tmp_path, monkeypatch, capsys):
    run = subprocess.run

    def drop_continuation(command, **kwargs):
        result = run(command, **kwargs)
        if command[0] == "pdftotext":
            lines = result.stdout.splitlines(keepends=True)
            missing, = [line for line in lines if b"incisos, do art. 30" in line]
            result.stdout = result.stdout.replace(missing, b"")
        return result

    monkeypatch.setattr(subprocess, "run", drop_continuation)
    assert main(["--source", "go_estadual", "--store-dir", str(tmp_path)]) != 0
    report = json.loads(capsys.readouterr().out)
    assert any("transcription" in error for error in report["errors"])
    assert not (tmp_path / "go_estadual.jsonl").exists()


def test_wrong_jurisdiction_rejected_before_publication(tmp_path, capsys):
    manifest = yaml.safe_load((ROOT / "overlay/manifests/rs_estadual.yaml").read_text())
    manifest["jurisdiction"] = "br.go.estadual"
    path = tmp_path / "wrong-jurisdiction.yaml"
    path.write_text(yaml.safe_dump(manifest))
    assert main(["--manifest", str(path), "--store-dir", str(tmp_path)]) != 0
    report = json.loads(capsys.readouterr().out)
    assert any("identity" in error for error in report["errors"])
    assert not (tmp_path / "rs_estadual.jsonl").exists()
