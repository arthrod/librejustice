import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from overlay.ingest.parsers.federal.camara_publication import discover, parse_version

BASE = Path(__file__).resolve().parents[5] / "overlay"
SAMPLE = json.loads((BASE / "fixtures/raw/federal/sample.json").read_bytes())
DETAIL = SAMPLE["secondary_url"]
ORIGINAL = DETAIL.replace("norma-pl", "publicacaooriginal-1-pl")
ROW = {"type": "LEI-n", "number": "8078", "date": "1990-09-11"}
DATE = "2026-12-06T00:00:00Z"


def test_publisher_roles_and_identity_scope():
    links = discover(SAMPLE["camara_html"].encode(), DETAIL)
    assert {x["url"] for x in links if x["role"] == "original"} == {ORIGINAL}
    assert {x["url"] for x in links if x["role"] == "compiled"} == {SAMPLE["camara_consolidated_url"]}
    html = f'<a href="{ORIGINAL.replace("365086", "999999")}">Texto - Publicação Original</a>'
    assert discover(html.encode(), DETAIL) == []


def test_original_portal_retains_act_and_excludes_navigation():
    with ZipFile(BASE / "inventories/federal/senate/acquisition-captures.zip") as archive:
        raw = archive.read("camara_5d4a0a10b95d0d9d.html")
    doc = parse_version(raw, ORIGINAL, "original", ROW, fetched_at=DATE)
    assert doc["capture"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert "O PRESIDENTE DA REPÚBLICA" in doc["text"] and "Este texto não substitui" not in doc["text"]
    assert not doc["consolidated"] and len(doc["articles"]) >= 118
    with pytest.raises(ValueError, match="identity"):
        parse_version(raw, ORIGINAL, "original", {**ROW, "type": "LCP"}, fetched_at=DATE)


def test_disjoint_incomplete_material():
    raw = b'<html><body><h1>LEI N&#186; 8.078, DE 11 DE SETEMBRO DE 1990</h1><p>Art. 1&#186; Conteudo.</p></body></html>'
    updated = SAMPLE["camara_consolidated_url"]
    doc = parse_version(raw, updated, "compiled", ROW, fetched_at=DATE, annex_urls=["annex.pdf"])
    assert doc["availability"] == "metadata_only" and doc["publication_gaps"]
    with pytest.raises(ValueError, match="edition"):
        parse_version(raw, updated, "original", ROW, fetched_at=DATE)


def test_original_bytes_cannot_be_relabeled_compiled():
    with ZipFile(BASE / "inventories/federal/senate/acquisition-captures.zip") as archive:
        original = archive.read("camara_5d4a0a10b95d0d9d.html")
    with pytest.raises(ValueError, match="edition"):
        parse_version(original, SAMPLE["camara_consolidated_url"], "compiled", ROW, fetched_at=DATE)


def test_edition_header_preserves_historical_suffix_and_visible_preamble():
    html = """<html><body><h1>LEI Nº 14-A, DE 16 DE OUTUBRO DE 1891</h1>
              <p>O Congresso decreta:</p><p>Art. 1º Fica instituído o cargo.</p></body></html>"""
    row = {"type": "LEI-n", "number": "14-A", "date": "1891-10-16"}
    url = "https://www2.camara.leg.br/legin/fed/lei/1824-1899/lei-14-a-16-outubro-1891-545766-publicacaooriginal-1-pl.html"
    doc = parse_version(html.encode(), url, "original", row, fetched_at=DATE)
    assert doc["availability"] == "full_text" and "O Congresso decreta:" in doc["text"]


def test_verified_title_precedes_cited_statute_in_ementa():
    raw = """<html><body><h1>LEI Nº 8.078, DE 11 DE SETEMBRO DE 1990</h1>
    <p>Altera a Lei nº 5, de 29 de abril de 1970.</p>
    <p>Art. 1º Esta lei entra em vigor.</p></body></html>""".encode()
    doc = parse_version(raw, SAMPLE["camara_consolidated_url"], "compiled", ROW, fetched_at=DATE)
    assert doc["availability"] == "full_text"
    assert "Altera a Lei nº 5" in doc["text"]


def test_distinguishes_annex_to_republication():
    prefix = DETAIL.removesuffix("norma-pl.html")
    html = f'<a href="{prefix}republicacao-anexo-pl.pdf">Republicação - Anexo</a>'
    assert discover(html.encode(), DETAIL) == [{"role": "republication_annex",
                                                "url": prefix + "republicacao-anexo-pl.pdf"}]


def test_operative_article_boundaries_exclude_indented_amendment():
    html = """<html><body><h1>LEI Nº 8.078, DE 11 DE SETEMBRO DE 1990</h1><p>Art. 1º É devido.</p>
      <p>Art. 2º 50% do valor será pago.</p><p>Art. 3º A lei passa a vigorar com a seguinte redação:</p>
      <dir><center>"CAPÍTULO X</center><center>Do Direito</center><br><br>
        Art. 108. Texto alterado." (NR)</dir>
      <center>CAPÍTULO II<br>Da vigência</center><br>Art. 4º Esta lei entra em vigor.</body></html>"""
    doc = parse_version(html.encode(), ORIGINAL, "original", ROW, fetched_at=DATE)
    assert [a["number"] for a in doc["articles"]] == ["1", "2", "3", "4"]
    assert "Art. 108." in doc["articles"][2]["text"]
    assert doc["availability"] == "full_text"


@pytest.mark.parametrize("description", [
    "Os vencimentos serão os das tabellas A, B, C e D.",
    "A despesa, na forma dos Anexos nºs 2 a 22, será distribuída."
    "<p>Anexo nº 2 - Congresso Nacional ... 12,00</p>",
])
def test_own_schedules_missing_after_signature(description):
    raw = f"""<html><body><h1>LEI Nº 8.078, DE 11 DE SETEMBRO DE 1990</h1>
    <p>Art. 1º {description}</p><p>Rio de Janeiro, em 2 de Dezembro de 1946.</p>
    <p>O PRESIDENTE</p></body></html>""".encode()
    doc = parse_version(raw, ORIGINAL, "original", ROW, fetched_at=DATE)
    assert doc["availability"] == "metadata_only"
    assert "referenced_schedule_absent_after_signature" in {g["reason"] for g in doc["publication_gaps"]}


def test_single_article_is_publisher_text():
    raw = """<html><body><h1>LEI Nº 8.078, DE 11 DE SETEMBRO DE 1990</h1>
    <p>Artigo único. Fica autorizado o crédito.</p></body></html>""".encode()
    doc = parse_version(raw, ORIGINAL, "original", ROW, fetched_at=DATE)
    assert [a["number"] for a in doc["articles"]] == ["único"]
    assert doc["availability"] == "full_text"


def test_external_amendment_is_never_an_asset_of_the_record():
    external = ORIGINAL.replace("365086", "999999")
    html = f'<html><body><a href="{external}">Anexos da lei modificadora</a></body></html>'
    assert discover(html.encode(), ORIGINAL) == []
