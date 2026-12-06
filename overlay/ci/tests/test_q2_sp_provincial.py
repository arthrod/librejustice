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
