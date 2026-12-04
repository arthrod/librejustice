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
