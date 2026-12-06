import gzip
from pathlib import Path

import pytest

from overlay.ingest.parsers.regional_html import df, mg

RAW = Path(__file__).resolve().parents[4] / "fixtures" / "raw"
MG = gzip.decompress((RAW / "mg_estadual/lei_25087_2024.html.gz").read_bytes())
DF = (RAW / "df_estadual/lei-7586-2024.html").read_bytes()


def test_mg_rejects_signed_excerpt_with_printed_omissions():
    raw = gzip.decompress((RAW / "mg_estadual/lei_9520_1987.html.gz").read_bytes())
    with pytest.raises(ValueError, match="printed omission marker"):
        mg.extract(raw)


def test_mg_keeps_quoted_amendment_in_its_enacting_article():
    doc = mg.extract(MG)
    assert (doc["number"], doc["date"], doc["publication_date"]) == (
        "25087",
        "2024-12-23",
        "2024-12-24",
    )
    assert [a["number"] for a in doc["articles"]] == ["1", "2"]
    assert "“Art. 16 – (…)" in doc["articles"][0]["text"]
    assert "assim definida em regulamento.”." in doc["articles"][0]["text"]
    assert doc["articles"][1]["text"].endswith("na data de sua publicação.")
    assert doc["text"].endswith("ROMEU ZEMA NETO")


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_mg_preserves_the_same_legal_text_in_both_publisher_encodings(encoding):
    assert mg.extract(MG.decode("cp1252").encode(encoding)) == mg.extract(MG)


def test_df_keeps_amendments_vetoes_suspension_and_republication():
    doc = df.extract(DF)
    assert (doc["number"], doc["date"], doc["publication_date"]) == (
        "7586",
        "2024-11-28",
        "2024-11-29",
    )
    first, suspended, third, fourth = doc["articles"]
    assert [a["number"] for a in doc["articles"]] == ["1", "2", "3", "4"]
    assert "VIII – (VETADO)" in first["text"] and "IX – (VETADO)" in first["text"]
    assert first["text"].endswith(" aferição da nota.”")
    assert "abono de ponto" not in doc["text"]
    assert suspended["text"] == "Art. 2º"
    assert len(suspended["editorial_notes"]) == 4
    assert [n[:4] for n in suspended["editorial_notes"][1:]] == ["§ 1º", "§ 2º", "§ 3º"]
    assert [n.split(" (")[0] for n in suspended["editorial_notes"][1:]] == [
        "§ 1º",
        "§ 2º",
        "§ 3º",
    ]
    assert all(
        "ADI 0729829-42.2025.8.07.0000" in n for n in suspended["editorial_notes"]
    )
    assert "hipóteses previstas nesta Lei." in third["text"]
    assert fourth["text"].endswith("da Lei nº 4.949, de 2012.")
    assert "Republicada em razão da correção" in doc["text"]
    assert "29/11/2024" in doc["text"] and "24/11/2026" in doc["text"]


@pytest.mark.parametrize(
    ("parser", "raw", "wrong", "tail"),
    [
        (mg, MG, b"25.087", b"ROMEU ZEMA NETO"),
        (df, DF, b"7.586", b"IBANEIS ROCHA"),
    ],
)
def test_wrong_act_or_missing_signed_ending_rejected(parser, raw, wrong, tail):
    for altered in (raw.replace(wrong, b"12345"), raw[: raw.index(tail)]):
        with pytest.raises(ValueError):
            parser.extract(altered)
