from overlay.ingest.parsers.sp_estadual import normalize


def test_refresh_retains_verified_periods_supported_by_current_wording(monkeypatch):
    old = [{"effective_from":"2000-01-01","effective_to":"2003-02-01","text":"Earlier"},
           {"effective_from":"2003-02-01","effective_to":None,"text":"Current wording"}]
    prior = {"availability":"full_text","articles":[{"number":"6","text":"Current wording","history":"verified","versions":old}]}
    for text, versions in (("Current wording", old), ("Different wording", old[:1])):
        new = {"articles":[{"number":"6","text":text,"history":"unavailable"}]}
        monkeypatch.setattr(normalize,"recover_capture",lambda *args, **kwargs:(new,"verified"))
        result, _ = normalize.recover(None,None,prior)
        assert result["articles"][0]["versions"] == versions


def test_separately_numbered_federal_resolution_is_a_citation():
    body = normalize.ActBody()
    body.feed('<body><h1>Lei</h1><p>Conforme a <a href="https://www.senado.leg.br/publicacoes/anais/pdf/Resolucoes/2007.pdf">Resolução do Senado Federal n° 7, de 21/06/2007</a>.</p></body>')
    assert not body.ambiguous and body.attachments == []


def test_browser_soft_wraps_do_not_split_statutory_headings_or_numbered_articles():
    import hashlib
    raw = """<html><body><h1>DECRETO\r\nNº 60.170,\r\nDE 20 DE FEVEREIRO DE 2014</h1>
    <div>Decreta:<br><span><b>Artigo\r\n1º -</b> Fica fixado o percentual em vinte por cento.</span><br>
    <span><b>Artigo\r\n2º -</b> Este decreto entra em vigor na data de sua publicação.</span></div></body></html>""".encode()
    doc = {"id":"urn:test","id_norma":"100","date":"2014-02-20","doc_type":"decreto","number":"60170","text":"Bonificação"}
    result = normalize.normalize(doc, raw, "https://www.al.sp.gov.br/test", hashlib.sha256(raw).hexdigest(), "2026-12-04")
    assert [a["number"] for a in result["articles"]] == ["1", "2"]
    assert "vinte por cento" in result["articles"][0]["text"]


def test_source_whitespace_within_preformatted_tables_is_preserved():
    body = normalize.ActBody()
    body.feed("<body><h1>LEI</h1><pre>1   20\n2   30</pre></body>")
    assert "1   20\n2   30" in "".join(body.body)


def test_first_word_export_heading_can_split_kind_number_and_date_across_spans():
    body = normalize.ActBody()
    body.feed("<body><p>&nbsp;</p><p><b>Decreto <span>Nº</span> 52.806, de 14 de março de 2008</b></p><p>Artigo 1º - Texto.</p></body>")
    assert normalize.title_match(" ".join(body.heading),"decreto","52806","2008-03-14")
    unrelated = normalize.ActBody()
    unrelated.feed("<body><p>Decreto</p><p>Nº 52.806, de 14 de março de 2008</p></body>")
    assert not unrelated.started
