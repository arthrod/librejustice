import json
from pathlib import Path

from overlay.ci.q2_sp_inline import restore


def test_law_3571_restores_both_inline_images_without_changing_status():
    root = Path(__file__).resolve().parents[3]
    evidence = json.loads((root / "overlay/inventories/sp_estadual/q2-37111-evidence.json").read_bytes())
    base = {
        "id_norma": "37111",
        "id": "urn:lex:br;sao.paulo:estadual:lei:1956-11-06;3571",
        "source_id": "sp_estadual",
        "source_url": "https://www.al.sp.gov.br/norma/37111",
        "availability": "metadata_only",
        "doc_type": "lei",
        "number": "3571",
        "date": "1956-11-06",
        "publication_date": "1956-11-08",
        "title": "Autoriza a modificação do contrato de financiamento",
        "text": "Autoriza a modificação do contrato de financiamento",
        "status": "revoked",
        "source_situation": "5",
        "capture": {"role": "inventory"},
    }
    result = restore(root, base, evidence)
    first, second = result["articles"]
    assert (first["number"], second["number"]) == ("1", "2")
    assert first["text"].endswith("1962 — Cr$ 600.000,00")
    assert "serem suprimidos os juros" in first["text"]
    assert result["text"].index("1962 — Cr$ 600.000,00") < result["text"].index(second["text"])
    assert "serem suprimidos os juros" not in second["text"]
    assert result["status"] == base["status"]
    assert result["publication_date"] == base["publication_date"]
    assert result["availability"] == "full_text"
    assert len(result["attachment_captures"]) == 2
