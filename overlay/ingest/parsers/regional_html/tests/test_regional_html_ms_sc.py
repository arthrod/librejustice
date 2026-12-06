"""Replay the pinned assemblies' texts and inspect their post-signature annexes."""

import json
import re

from overlay.ingest.core.runner import run_ingest


def replay(uf, store):
    source = f"{uf}_estadual"
    code, report = run_ingest(source_id=source, store_dir=store)
    assert code == 0, report["errors"]
    assert (report["inventory_count"], report["full_text"], report["failed"]) == (
        1,
        1,
        0,
    )
    doc = json.loads((store / f"{source}.jsonl").read_text())
    assert doc["status"] == "unknown"
    return doc


def test_ms_keeps_all_primary_articles_and_six_regulations(tmp_path):
    doc = replay("ms", tmp_path)
    assert (doc["number"], doc["date"], doc["publication_date"]) == (
        "6278",
        "2024-07-16",
        "2024-07-17",
    )
    assert [a["number"] for a in doc["articles"]] == [str(i) for i in range(1, 306)]
    assert "Lei 6.064, de 1 de junho de 2023" in doc["articles"][303]["text"]
    assert "Campo Grande" not in doc["articles"][-1]["text"]
    assert "nos autos do processo a partir de quando o servidor" in doc["text"]
    assert "limitada a vinte horas-atividade mensais" in doc["text"]
    annex = doc["text"].split("ANEXO DA LEI Nº 6.278", 1)[1]
    assert [s for s in annex.splitlines() if s.startswith("REGULAMENTO ")] == [
        f"REGULAMENTO {n}" for n in ("I", "II", "III", "IV", "V", "VI")
    ]
    for section, last in zip(
        annex.split("REGULAMENTO ")[1:], [4, 5, 13, 5, 3, 8], strict=True
    ):
        assert re.findall(r"^Art\. (\d+)", section, re.MULTILINE) == [
            str(i) for i in range(1, last + 1)
        ]
    assert annex.rstrip().endswith(
        "Art. 8º Este regulamento entrará em vigor na data de sua publicação."
    )


def test_sc_keeps_the_amended_table_and_closing_note(tmp_path):
    doc = replay("sc", tmp_path)
    assert (doc["number"], doc["date"], doc["publication_date"]) == (
        "18969",
        "2024-07-08",
        "2024-07-09",
    )
    assert [a["number"] for a in doc["articles"]] == ["1", "2", "3"]
    assert "Lei nº 18.278, de 20 de dezembro de 2021" in doc["articles"][1]["text"]
    assert "ANEXO" not in doc["articles"][-1]["text"]
    annex = doc["text"].split("Governador do Estado, em exercício", 1)[1]
    assert "NAVEGANTES" in annex and "LEIS" in annex
    assert "Associação Esportiva Sócio Cultural Navegantes que Ginga pela Vida" in annex
    assert annex.rstrip().endswith("” (NR)")
