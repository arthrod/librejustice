from hashlib import sha256
from urllib.request import OpenerDirector

import pytest

from overlay.ingest.parsers.federal.pilot_replay import replay_record


URN = "urn:lex:br:federal:lei:1990-09-11;123"
BASE = "https://legis.senado.leg.br/norma/42/publicacao/"
OBSERVED = "2026-12-03T23:05:00Z"


@pytest.fixture
def act(tmp_path, monkeypatch):
    def forbid_network(*args):
        pytest.fail("offline replay opened a network connection")

    monkeypatch.setattr(OpenerDirector, "open", forbid_network)
    pub = "<html><body><p>Art. 1º Educação (inclusive nas escolas).</p></body></html>"
    original = pub.encode("cp1252")
    compiled = pub.replace("escolas", "universidades").encode()
    (tmp_path / "senado_pub_42_8.html").write_bytes(original)
    (tmp_path / "senado_pub_42_9.html").write_bytes(compiled)
    (tmp_path / "senado_pub_42_11.html").write_text(
        "<html><body><p>Republicação parcial.</p><p>Art. 52. Multa.</p></body></html>"
    )
    pubs = "".join(f"<publicacao><tipo>{kind}</tipo><idBinario>{number}</idBinario></publicacao>"
                   for kind, number in [("PUB", 8), ("ATMVA", 9), ("PUB", 10), ("REP", 11)])
    xml = (f'<DetalheDocumento><documentos><documento id="42"><identificacao><tipo>LEI-n</tipo>'
           f'<numero>123</numero><dataassinatura>11/09/1990</dataassinatura>'
           f'<urlDocumento>https://normas.leg.br/?urn={URN}</urlDocumento></identificacao>'
           f'<publicacoes>{pubs}</publicacoes><vides/></documento></documentos></DetalheDocumento>')
    path = tmp_path / f"senado_urn_{sha256(URN.encode()).hexdigest()[:16]}.xml"
    path.write_text(xml)
    return {
        "id": URN, "source_id": "federal", "jurisdiction": "br.federal",
        "licence": "Public domain", "number": "123", "date": "1990-09-11",
        "source_url": BASE + "9", "fetched_at": OBSERVED,
        "discovery": {"id": URN, "capture": {"role": "act_record"}},
        "capture": {"media_type": "text/html", "role": "consolidated_text",
                    "sha256": sha256(compiled).hexdigest()},
    }, path


def test_replay_keeps_editions_and_partial_republication_separate(tmp_path, act):
    baseline, path = act
    primary, editions, evidence = replay_record(baseline, tmp_path)
    assert primary["source_url"] == baseline["source_url"]
    assert primary["discovery"] == baseline["discovery"]
    assert primary["capture"]["sha256"] == baseline["capture"]["sha256"]
    assert "universidades" in primary["articles"][0]["text"]
    by_role = {item["edition_role"]: item for item in editions}
    assert set(by_role) == {"original", "compiled", "republication"}
    original = by_role["original"]
    assert "Educação (inclusive nas escolas)" in original["text"]
    assert original["capture"]["sha256"] == sha256((tmp_path / "senado_pub_42_8.html").read_bytes()).hexdigest()
    assert by_role["republication"]["availability"] == "metadata_only"
    assert evidence["senate_type"] == "LEI-n"
    assert evidence["detail"]["sha256"] == sha256(path.read_bytes()).hexdigest()
    assert [p["url"] for p in evidence["uncaptured_publications"]] == [BASE + "10"]


@pytest.mark.parametrize("failure", ["swapped_xml", "ambiguous_xml", "wrong_digest", "unlinked_publication"])
def test_replay_refuses_unbound_evidence(tmp_path, act, failure):
    baseline, path = act
    if failure == "swapped_xml":
        path.write_text(path.read_text().replace(";123</urlDocumento>", ";124</urlDocumento>"))
    elif failure == "ambiguous_xml":
        path.write_text(path.read_text().replace("</documentos>", '<documento id="99"/></documentos>'))
    elif failure == "wrong_digest":
        baseline["capture"]["sha256"] = "0" * 64
    else:
        path.write_text(path.read_text().replace("<idBinario>9", "<idBinario>22"))
    with pytest.raises(ValueError):
        replay_record(baseline, tmp_path)


def test_alternate_edition_cannot_inherit_primary_capture_time_or_status(tmp_path, act):
    baseline, _ = act
    primary, variants, _ = replay_record(baseline, tmp_path)
    original = next(v for v in variants if v["edition_role"] == "original")
    assert original.get("fetched_at") is None
    assert original["capture"].get("retrieved_at") is None
    assert original["status"] == "unknown"
    assert "status_evidence" not in original
    assert "act_history" not in original
    assert primary["fetched_at"] == OBSERVED
    assert primary["status_evidence"]["observation_date"] == OBSERVED[:10]


def test_cdc_original_rejects_changed_f2_bytes(monkeypatch, tmp_path):
    from xml.etree.ElementTree import fromstring
    from zipfile import ZipFile
    from overlay.ingest.parsers.federal import pilot_replay as replay

    with ZipFile(replay.DATA / "acquisition-captures.zip") as z:
        xmlfile = "senado_urn_abad31d2c9d3fb0d.xml"
        rawxml = z.read(xmlfile)
        urn = fromstring(rawxml).findtext(".//identificacao/urlDocumento").split("urn=")[1]
        raw = z.read("senado_pub_549954_34619932.html")
        changed = z.read("camara_5d4a0a10b95d0d9d.html") + b" "
    (tmp_path / xmlfile).write_bytes(rawxml)
    (tmp_path / "senado_pub_549954_34619932.html").write_bytes(raw)
    with ZipFile(tmp_path / "acquisition-captures.zip", "w") as z:
        z.writestr("camara_5d4a0a10b95d0d9d.html", changed)
    monkeypatch.setattr(replay, "DATA", tmp_path)
    baseline = {"id": urn, "date": "1990-09-11", "number": "8078",
                "licence": "Public domain", "source_id": "federal", "jurisdiction": "br.federal",
                "fetched_at": OBSERVED, "source_url": BASE.replace("/42/", "/549954/") + "34619932",
                "capture": {"sha256": sha256(raw).hexdigest(), "media_type": "text/html"}}
    with pytest.raises(ValueError, match="digest"):
        replay_record(baseline, tmp_path)


def test_standalone_publication_includes_amended_ementa_and_excludes_portal_masthead():
    from overlay.ingest.parsers.federal.official_sources import extract_articles_from_html

    title = "LEI Nº 123, DE 11 DE SETEMBRO DE 1990"
    note = "Dispõe sobre consumo. (Ementa com redação dada pela Lei nº 321.)"
    article = "Art. 1º Regra de proteção."
    html = (f"<html><body><header>Início</header><p>Centro de Documentação</p><p>{title}</p>"
            f"<p>{note}</p><nav>Ir para pesquisa</nav><p>{article}</p></body></html>")
    text, articles = extract_articles_from_html(html)
    assert text == "\n\n".join([title, note, article])
    assert articles[0]["text"] == article


def test_archived_lgpd_retains_the_editorial_note_before_article_one(tmp_path):
    from pathlib import Path
    from overlay.ingest.parsers.federal.official_sources import extract_articles_from_html
    from overlay.ingest.parsers.federal.verify_publication_sample import verify
    import json

    root = Path(__file__).resolve().parents[4]
    raw = (root / "fixtures/raw/federal/lgpd_camara_updated.html").read_bytes()
    text, _ = extract_articles_from_html(raw.decode())
    assert "Lei Geral de Proteção de Dados Pessoais (LGPD) (Ementa com redação dada pela Lei nº 13.853, de 8/7/2019)" in text
    assert "Centro de Documentação" not in text
    url = "https://www2.camara.leg.br/legin/fed/lgpd-normaatualizada.html"
    (tmp_path / f"camara_{sha256(url.encode()).hexdigest()[:16]}.html").write_bytes(raw)
    census = tmp_path / "federal.jsonl"
    census.write_text(json.dumps({"id": "lgpd", "doc_type": "lei", "source_url": url,
                                 "capture": {"sha256": sha256(raw).hexdigest()}}))
    assert verify(census, tmp_path, 1)["buckets"] == {"full_text": 1}
