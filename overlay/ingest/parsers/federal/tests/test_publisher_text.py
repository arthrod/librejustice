import pytest

from overlay.ingest.parsers.federal import official_sources as sources


def test_original_act_precedes_partial_republication():
    data = b"""<root><documento id="8">
    <publicacao><tipo>REP</tipo><idBinario>99</idBinario></publicacao>
    <publicacao><tipo>PUB</tipo><idBinario>10</idBinario></publicacao>
    </documento></root>"""
    assert sources.select_senado_publication(data) == ("8", "10", False)


def test_senado_document_retains_preamble_and_annex_but_excludes_outer_portal():
    html = """<html><body><p>Portal de navegação</p>
    <html><head><title>Arquivo</title></head><body>
    <p>O Presidente da República decreta:</p><p>Artigo 1° Texto da disposição.</p>
    <p>Artigo. 2° Vigência.</p><p>ANEXO — Lista de equipamentos</p>
    <p>Equipamento A</p></body></html><div>Menu do Senado</div></body></html>"""
    text, articles = sources.extract_articles_from_html(html)
    assert [a["number"] for a in articles] == ["1", "2"]
    assert "O Presidente da República" in text and "Equipamento A" in text
    assert "Menu do Senado" not in text and "Portal de navegação" not in text
    assert "Menu do Senado" not in articles[-1]["text"]


def test_senado_rejects_publication_of_a_different_norm(monkeypatch, tmp_path):
    urn = "urn:lex:br:federal:decreto:1988-03-09;95803"
    other = "urn:lex:br:federal:decreto:1988-03-10;95804"
    xml = f"<root><documento id='123'><identificacao><urlDocumento>https://normas.leg.br/?urn={other}</urlDocumento></identificacao></documento></root>"
    monkeypatch.setattr(sources, "fetch_senado_urn_xml", lambda *a, **kw: xml.encode())
    with pytest.raises(ValueError, match="identity"):
        sources.fetch_and_parse_urn(urn, {}, tmp_path)


def test_original_publication_bytes_preserved_when_decoding_legacy_accents(monkeypatch, tmp_path):
    raw = "<html><p>Art. 1º Educação.</p></html>".encode("cp1252")
    monkeypatch.setattr(sources, "_fetch_bytes_with_retry", lambda url: raw)
    assert sources.fetch_senado_publication_html("123", "456", tmp_path) == raw.decode("cp1252")
    assert (tmp_path / "senado_pub_123_456.html").read_bytes() == raw


def test_table_annex_keeps_cells_and_operative_parenthetical():
    body = """<p>Art. 1º Aplica-se a tabela (exceto aos menores).</p>
    <p>ANEXO I</p><table><tr><th>Faixa</th><th>Valor</th></tr>
    <tr><td>A</td><td>10 (dez)</td></tr></table>"""
    text, articles = sources.extract_articles_from_html(body)
    assert "Faixa Valor" in text and "A 10 (dez)" in text
    assert articles[0]["text"] == "Art. 1º Aplica-se a tabela (exceto aos menores)."


def test_partial_republication_retains_passage_without_full_text_credit():
    from pathlib import Path
    capture = Path(__file__).resolve().parents[4] / "fixtures/raw/federal/lgpd_republicacao_parcial.html"
    doc = sources.parse_camara_html_document(capture.read_bytes(), {})
    assert doc["articles"][0]["number"] == "52"
    assert doc["availability"] == "metadata_only"


def test_an_open_html_document_cannot_establish_full_text():
    doc = sources.parse_camara_html_document("<html><body><p>Art. 1º Texto inicial.</p>", {})
    assert doc["availability"] == "metadata_only"
    assert {"reason": "incomplete_html"} in doc["publication_gaps"]


def test_catalogued_camara_edition_is_identified_from_the_captured_heading(tmp_path):
    import hashlib
    import yaml

    raw = """<html><body><h1>LEI Nº 12.345, DE 10 DE JANEIRO DE 2020</h1>
    <p>Art. 1º Regra geral (inclusive aos domingos).</p></body></html>""".encode()
    url = "https://www2.camara.leg.br/legin/fed/lei/2020/edicao-normaatualizada-pl.html"
    capture = tmp_path / "edition.html"
    capture.write_bytes(raw)
    registry = tmp_path / "overlay/fixtures/captures.yaml"
    registry.parent.mkdir(parents=True)
    registry.write_text(yaml.safe_dump({"captures": [{
        "url": url, "role": "consolidated_text", "path": capture.name,
        "sha256": hashlib.sha256(raw).hexdigest(),
    }]}))
    assert sources._camara_publications(tmp_path) == {"urn:lex:br:federal:lei:2020-01-10;12345": url}

def test_offline_record_rejects_status_links_for_a_different_act():
    xml = "<root><documento><identificacao><urlDocumento>https://normas.leg.br/?urn=urn:lex:br:federal:decreto:1988-03-10;95804</urlDocumento></identificacao></documento></root>"
    with pytest.raises(ValueError, match="identity"):
        sources.parse_senado_document({"senado_xml": xml, "urn": "urn:lex:br:federal:decreto:1988-03-09;95803"}, {})
