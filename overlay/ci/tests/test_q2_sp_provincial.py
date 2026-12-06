import gzip
from pathlib import Path

from overlay.ci.q2_sp_provincial import extract


def test_1873_provincial_act_recovers_all_original_provisions():
    root = Path(__file__).resolve().parents[3]
    raw = gzip.decompress((root / "overlay/fixtures/raw/sp_estadual/q2-139049/lei-69.html.gz").read_bytes())
    body, articles = extract(raw)
    assert [article["number"] for article in articles] == list(map(str, range(1, 10)))
    assert "Faxina" in articles[0]["text"]
    assert "§ 1.º" in articles[1]["text"]
    assert "José Ignacio Bueno" in articles[6]["text"]
    assert "Mando, portanto" not in articles[8]["text"]
    assert "JOÃO THEODORO XAVIER" in body
    assert "Publicada na Secretaria do Governo" in body


def test_six_archived_acts_preserve_single_article_lists_and_unnumbered_repeal():
    import json

    root = Path(__file__).resolve().parents[3]
    evidence = json.loads((root / "overlay/inventories/sp_estadual/q2-archived-six-evidence.json").read_bytes())
    results = {
        e["id_norma"]: extract(gzip.decompress((root / e["capture"]["path"]).read_bytes()), e)
        for e in evidence
    }
    assert len(results) == 6
    assert results["140133"][1][0]["number"] == "único"
    assert "uma para o sexo masculino na Capella Velha" in results["138069"][1][0]["text"]
    assert "Revogadas as disposições em contrario." in results["138521"][0]
    assert "Revogadas as disposições em contrario." not in results["138521"][1][-1]["text"]
    assert "trinta réis por quinze kilos de café" in results["138283"][1][1]["text"]
    assert "Maria Ramos Gonzales" in results["72366"][1][0]["text"]


def test_formal_sample_texts_preserve_source_quirks_and_operative_boundaries():
    import json

    root = Path(__file__).resolve().parents[3]
    evidence = json.loads((root / "overlay/inventories/sp_estadual/q2-formal-six-evidence.json").read_bytes())
    results = {
        e["id_norma"]: extract(gzip.decompress((root / e["capture"]["path"]).read_bytes()), e)
        for e in evidence
    }
    assert len(results) == 6
    assert "Parágrafo único" in results["29414"][1][1]["text"]
    assert results["64075"][0].startswith("LEI N. 3.119")
    assert results["64417"][1][0]["number"] == "único"
    assert "§ 2.º" in results["64521"][1][1]["text"]
    assert "6 de Janeiro de 1922" in results["66097"][0]


def test_reviewed_tables_keep_original_order_and_separate_printed_corrections():
    import json

    root = Path(__file__).resolve().parents[3]
    evidence = json.loads((root / "overlay/inventories/sp_estadual/q2-formal-inline-evidence.json").read_bytes())
    results = {
        e["id_norma"]: extract(gzip.decompress((root / e["capture"]["path"]).read_bytes()), e)
        for e in evidence
    }
    original, articles = results["39707"]
    assert articles[0]["text"].index("25.200.000,00") < articles[0]["text"].index("Parágrafo único")
    assert original.count("Cr$ 25.200.000,00") == 1
    original, articles = results["40202"]
    assert "Amigos de Interlagos" in articles[3]["text"]
    assert "Utriusque Lombardise" in articles[3]["text"]
    assert "Utriusque Lombardiae" in original[original.index("Retificação"):]
    original, articles = results["43455"]
    assert articles[3]["text"].index("André Luiz") < articles[3]["text"].index("Circolo Italiano")
    assert "Prefeitura Municipal, para:" in original[original.index("Retificação"):]
    original, articles = results["65084"]
    assert articles[-1]["number"] == "anexo" and "9:600$600" in articles[-1]["text"]
    assert "9:600$600" in original
    assert "tres amanuenses" in articles[2]["text"]
