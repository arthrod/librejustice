import json
from pathlib import Path

import pytest

from overlay.ingest.core.runner import run_ingest
from overlay.native.export import native_document


def test_all_2024_sef_originals_replay_through_store_and_native(tmp_path):
    code, report = run_ingest(source_id="mg_estadual", store_dir=tmp_path)
    assert code == 0, report["errors"]
    assert (report["inventory_count"], report["index_count"], report["full_text"]) == (231, 231, 42)
    assert (report["metadata_only"], report["failed"]) == (189, 0)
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
    assert len(rows) == 231
    assert "8137" not in rows  # The fiscal directory expressly labels it federal.
    assert rows["24313"]["availability"] == "metadata_only"
    assert len(rows["24112"]["articles"]) == 4
    fees = rows["25974"]
    assert len(fees["articles"]) == 23
    assert "noventa dias" in fees["articles"][-1]["text"]
    assert "commencement_date" not in fees
    assert "| | por vez, dia, unidade, função, processo, documento, sessão | por mês | por ano" in fees["text"]
    partial = rows["24431"]
    assert partial["date"] == "2023-09-14"
    assert partial["availability"] == "metadata_only"
    assert partial["capture"]["role"] == "inventory"
    assert partial["text"] == "" and not partial["articles"]
    assert rows["24470"]["source_url"] == partial["inventory_page"]["url"]
    for number, count in {"23705": 6, "23869": 7, "24612": 8, "25359": 22, "25525": 10}.items():
        law = rows[number]
        assert [article["number"] for article in law["articles"]] == [str(i) for i in range(1, count + 1)]
        assert law["publication_date"] >= law["date"]
        assert "ROMEU ZEMA NETO" in law["text"]
    for number, count in {"23801": 35, "23894": 6, "24632": 20, "25367": 9, "25378": 18}.items():
        law = rows[number]
        assert [article["number"] for article in law["articles"]] == [str(i) for i in range(1, count + 1)]
    assert rows["23894"]["articles"][0]["text"] == "Art. 1º - VETADO"
    assert "433,95 | 136,48 | 570,43" in rows["24632"]["text"]
    assert "ANEXO (a que se refere o art. 8º" in rows["25367"]["text"]
    phased = rows["25378"]
    effect_lines = phased["articles"][-1]["text"].splitlines()[1:]
    for line, timing, scope in zip(effect_lines, ("terceiro mês", "do mês", "segundo mês"),
                                   ("art. 2º", "art. 5º", "demais dispositivos"), strict=True):
        assert timing in line and scope in line
    assert phased["commencement_date"] == phased["publication_date"] == "2025-07-24"
    assert "retroactive_effects_from" not in phased and "effects_from" not in phased
    assert rows["25367"]["commencement_date"] == "2025-08-01"
    assert rows["25367"]["publication_date"] == "2025-07-22"
    assert "nota XII" in rows["23705"]["articles"][2]["text"]
    assert "Art. 33" in rows["24612"]["text"]
    telecom = rows["25525"]
    assert "noventa dias" in telecom["articles"][-1]["text"]
    assert telecom["commencement_date"] == "2026-01-07"
    assert telecom["commencement_evidence"]["source_url"].endswith("/LEI/25525/2025")
    assert "Início de vigência do ato: 2026-01-07." in native_document(telecom)["articles"][0]["nota"]

    from overlay.ingest.parsers.mg_sef import apply_assembly_commencement
    observations_path = registry_path.parent.parent / "inventories/mg_estadual/almg-commencement.json"
    observation = json.loads(observations_path.read_bytes())[telecom["id"]]
    different_edition = {**telecom, "capture": {**telecom["capture"], "sha256": "0" * 64}}
    with pytest.raises(ValueError, match="bound to a different SEF edition"):
        apply_assembly_commencement(different_edition, observation)
    with pytest.raises(ValueError, match="conflicts with the SEF act"):
        apply_assembly_commencement(telecom, {**observation, "reference_text": "Esta lei entra em vigor em 8/1/2026."})
    assert "consórcios microrregionais" in rows["24398"]["articles"][2]["text"]
    fem = rows["24471"]
    assert fem["commencement_date"] == fem["publication_date"] == "2023-09-30"
    assert "após decorridos noventa dias" in fem["articles"][-1]["text"]
    assert "primeiro emplacamento" in rows["25716"]["articles"][1]["text"]
    assert len(rows["25716"]["articles"]) == 4
    assert "noventa dias" in rows["23589"]["articles"][0]["text"]
    assert rows["23589"]["commencement_date"] == "2020-03-10"
    refunds = rows["23858"]
    assert refunds["commencement_date"] == "2021-10-29"
    assert refunds["commencement_evidence"]["source_url"].endswith("/LEI/23858/2021")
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
    assert (code, report["inventory_count"], report["duplicate"]) == (0, 9, 9)
    assert store.read_bytes() == before


def test_sef_commencement_declines_invalid_and_qualified_dates():
    from overlay.ingest.parsers.regional_html.mg import final_commencement

    published = "2025-07-24"
    opening = "Art. 18 – Esta lei entra em vigor "
    assert final_commencement(opening + "em 23 de julho de 2025.", published) is None
    assert final_commencement(opening + "em 31 de setembro de 2025.", published) is None
    assert final_commencement(opening + "em 1º de agosto de 2025, salvo o art. 2º.", published) is None
    assert final_commencement(
        opening + "na data de sua publicação, produzindo efeitos:\n"
        "I – a partir do primeiro dia do mês subsequente ao de sua publicação, relativamente ao art. 5º;\n"
        "II – ressalvado o art. 2º, que entra em vigor em data posterior.",
        published,
    ) is None


def test_sef_originals_allow_verified_signature_and_veto_layouts():
    import gzip

    from overlay.ingest.parsers.regional_html.mg import extract

    archive = Path(__file__).resolve().parents[4] / "inventories/mg_estadual/chronological"
    for key, signer, count in (
        ("2025-25144", "ROMEU ZEMA NETO", 49),
        ("2025-25540", "MATEUS SIMÕES DE ALMEIDA", 2),
        ("2025-25626", "ROMEU ZEMA NETO", 7),
        ("2026-25933", "MATEUS SIMÕES DE ALMEIDA", 4),
    ):
        receipt = json.loads((archive / "receipts" / f"{key}.json").read_bytes())
        original = gzip.decompress((archive / "blobs" / f"{receipt['sha256']}.gz").read_bytes())
        result = extract(original)
        assert result["number"] == key.split("-")[1]
        assert [a["number"] for a in result["articles"]] == [str(i) for i in range(1, count + 1)]
        assert signer in result["text"]
        if key == "2025-25144":
            assert result["text"].endswith("ROMEU ZEMA NETO\nANEXO VETADO")
            assert "ANEXO VETADO" not in result["articles"][-1]["text"]



def test_legacy_sef_original_preserves_two_line_heading_and_publication():
    import gzip

    from overlay.ingest.parsers.regional_html.mg import extract

    archive = Path(__file__).resolve().parents[4] / "inventories/mg_estadual/chronological"
    receipt = json.loads((archive / "receipts/1990-10102.json").read_bytes())
    original = gzip.decompress((archive / "blobs" / f"{receipt['sha256']}.gz").read_bytes())
    law = extract(original)
    assert (law["number"], law["date"], law["publication_date"]) == ("10102", "1990-01-25", "1990-01-26")
    assert law["commencement_date"] == "1990-01-26"
    assert [article["number"] for article in law["articles"]] == ["1", "2", "3", "4"]
    assert "Art. 7º." in law["articles"][0]["text"] and "radiodifusão sonora" in law["articles"][0]["text"]
    assert "Art. 2º - - Ficam revogados" in law["articles"][1]["text"]
    assert law["text"].endswith("NEWTON CARDOSO\nGovernador do Estado")
    with pytest.raises(ValueError, match="legacy MG gazette or signature layout"):
        extract(original.replace(b"(MG DE 26/01/1990)", b"(MG DE 26/01)"))
    receipt = json.loads((archive / "receipts/1989-9944.json").read_bytes())
    law_html = gzip.decompress((archive / "blobs" / f"{receipt['sha256']}.gz").read_bytes())
    historic = extract(law_html)
    assert [a["number"] for a in historic["articles"]] == [str(i) for i in range(1, 12)]
    assert "parcelamento" in historic["articles"][7]["text"]
    assert 'Art. 9º - ...' in historic["articles"][7]["text"]
    assert "motocicletas" in historic["articles"][8]["text"]
    assert "retroagindo seus efeitos:" in historic["articles"][9]["text"]
    assert "retroactive_effects_from" not in historic
    with pytest.raises(ValueError, match="unresolved article boundary"):
        extract(law_html + b"\n")


def test_sef_spanning_table_headers_keep_columns_aligned():
    import gzip

    from overlay.ingest.parsers.regional_html.mg import extract

    archive = Path(__file__).resolve().parents[4] / "inventories/mg_estadual/chronological"
    receipt = json.loads((archive / "receipts/2022-24112.json").read_bytes())
    original = gzip.decompress((archive / "blobs" / f"{receipt['sha256']}.gz").read_bytes())
    law = extract(original)
    assert (law["number"], law["publication_date"]) == ("24112", "2022-05-31")
    assert "Item | Discriminação | Quantidade (UFEMG) | |" in law["text"]
    assert "| | Por vez unidade | Por dia | Por ano" in law["text"]
    item = next(line for line in law["text"].splitlines() if line.startswith("4.8 |"))
    assert item.endswith(" | | | Calculada na forma do art. 115-A”")



def test_sef_table_rejects_conflicting_spans():
    from overlay.ingest.parsers.regional_html.mg import table_rows

    table = ("<table><tr><td>first</td><td rowspan='2'>second</td></tr>"
             "<tr><td colspan='2'>overlap</td></tr></table>")
    with pytest.raises(ValueError, match="invalid span"):
        table_rows([table])


@pytest.mark.parametrize(("number", "published", "decree"), [
    ("23628", "2020-04-02", "47.913"),
    ("23637", "2020-05-01", "47.976"),
])
def test_sef_preserves_decree_references_after_signature(number, published, decree):
    import gzip

    from overlay.ingest.parsers.regional_html.mg import extract

    archive = Path(__file__).resolve().parents[4] / "inventories/mg_estadual/chronological"
    receipt = json.loads((archive / "receipts" / f"2020-{number}.json").read_bytes())
    raw = gzip.decompress((archive / "blobs" / f"{receipt['sha256']}.gz").read_bytes())
    result = extract(raw)
    assert [article["number"] for article in result["articles"]] == ["1", "2", "3"]
    assert result["publication_date"] == result["commencement_date"] == published
    assert f"ROMEU ZEMA NETO\nVide:\n1 - Decreto nº {decree}" in result["text"]
    assert decree not in result["articles"][-1]["text"]

    unexpected = raw.replace(decree.encode(), b"unknown")
    assert unexpected != raw
    with pytest.raises(ValueError, match="unexpected text after MG signature"):
        extract(unexpected)
