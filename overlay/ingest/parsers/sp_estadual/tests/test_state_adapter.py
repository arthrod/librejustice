"""Exercise the state interface on the captured assembly inventory and full text."""
from pathlib import Path

import yaml

from overlay.ingest.parsers import sp_estadual

OVERLAY = Path(__file__).resolve().parents[4]
RAW = OVERLAY / "fixtures/raw/sp_estadual"


def test_state_contract_replays_the_publisher_inventory_and_article(monkeypatch):
    manifest = yaml.safe_load((OVERLAY / "manifests/sp_estadual.yaml").read_text())
    xml = (RAW / "alesp_normas_excerpt.xml").read_bytes()
    assert hasattr(sp_estadual, "StateAdapter")
    adapter = sp_estadual.StateAdapter(manifest, inventory_bytes=xml)
    indexed = list(adapter.inventory().documents)
    assert indexed == list(sp_estadual.parse_inventory(xml, manifest).documents)
    act = next(row for row in indexed if row["id_norma"] == "2035")
    body = (RAW / "lc944_2003.html").read_bytes()
    monkeypatch.setattr(sp_estadual.alesp, "_fetch_cached_or_remote", lambda *a, **kw: body)
    capture = adapter.fetch(act)
    doc = adapter.parse(capture)
    assert capture.content == body
    assert doc["capture"]["sha256"] == capture.sha256
    assert (doc["id"], doc["status"]) == (act["id"], adapter.status(act))
    assert doc["availability"] == "full_text"
    assert doc["publication_date"] == act["publication_date"]


def test_restarted_state_ingestion_accounts_for_every_fixture_and_identifies_itself(tmp_path, monkeypatch):
    from hashlib import sha256
    from io import BytesIO
    from urllib.error import HTTPError
    from urllib import request

    manifest = yaml.safe_load((OVERLAY / "manifests/sp_estadual.yaml").read_text())
    selected = manifest["index_count_query"]["full_text_acts"]
    files = {manifest["url"]: RAW / "alesp_normas_excerpt.xml",
             selected["8716"]: RAW / "lc863_1999_versioned.html",
             selected["2035"]: RAW / "lc944_2003.html"}
    requests = []
    def observe(req, **kwargs):
        requests.append((req.full_url, req.get_header("User-agent")))
        if req.full_url not in files:
            raise HTTPError(req.full_url, 404, "Unpublished fixture", {}, None)
        return BytesIO(files[req.full_url].read_bytes())

    monkeypatch.setattr(request, "urlopen", observe)
    monkeypatch.setenv("JL_CACHE_DIR", str(tmp_path))
    first = sp_estadual.parse_inventory(None, manifest)
    assert requests and all("Mozilla" not in ua and "https://" in ua for _, ua in requests)

    from overlay.ingest.core.tests.state_conformance import check_snapshot
    prefix = "urn:lex:br;sao.paulo:estadual:"
    older = prefix + "lei.complementar:1999-12-29;863"
    newer = prefix + "lei.complementar:2003-06-26;944"
    ages = {older: sha256(files[selected["8716"]].read_bytes()).hexdigest(),
            newer: sha256(files[selected["2035"]].read_bytes()).hexdigest()}
    missing = {prefix + "constituicao:1989-10-05;seq-alesp-155101"}
    metadata = {prefix + "lei:2026-11-27;18515", prefix + "lei:2026-11-27;18516"}
    index_digest = sha256(files[manifest["url"]].read_bytes()).hexdigest()
    before = check_snapshot(first, full=ages, metadata=metadata, failed=missing, index_digest=index_digest)
    requests.clear()
    replay = check_snapshot(sp_estadual.parse_inventory(None, manifest), full=ages,
                            metadata=metadata, failed=missing, index_digest=index_digest)
    assert [url for url, _ in requests] == [selected["155101"]]
    assert replay.keys() == before.keys()
    article = next(a for a in replay[older]["articles"] if a["number"] == "6")
    old, new = article["versions"]
    assert (old["status"], old["effective_to"], new["effective_from"]) == ("superseded", "2003-07-26", "2003-07-27")
    assert "Parágrafo único" not in old["text"] and "Parágrafo único" in new["text"]


def test_wrong_publisher_text_fails_even_outside_manifest_selection(monkeypatch):
    import pytest

    manifest = yaml.safe_load((OVERLAY / "manifests/sp_estadual.yaml").read_text())
    adapter = sp_estadual.StateAdapter(manifest, inventory_bytes=(RAW / "alesp_normas_excerpt.xml").read_bytes())
    act = next(row for row in adapter.inventory().documents if row["number"] == "18515")
    monkeypatch.setattr(sp_estadual.alesp, "_fetch_cached_or_remote",
                        lambda *a, **kw: (RAW / "lc944_2003.html").read_bytes())
    with pytest.raises(ValueError, match="does not identify"):
        adapter.parse(adapter.fetch(act))


def test_missing_ficha_uses_official_act_endpoint(monkeypatch):
    import re
    manifest = yaml.safe_load((OVERLAY / "manifests/sp_estadual.yaml").read_text())
    xml = re.sub(rb"<urlFicha>[^<]+</urlFicha>", b"", (RAW / "alesp_normas_excerpt.xml").read_bytes())
    adapter = sp_estadual.StateAdapter(manifest, inventory_bytes=xml, selected_urls={})
    act = next(row for row in adapter.inventory().documents if row["id_norma"] == "8716")
    seen = []
    def unavailable(url, **kwargs):
        seen.append(url)
        raise OSError("unavailable")
    monkeypatch.setattr(sp_estadual.alesp, "_fetch_cached_or_remote", unavailable)
    import pytest
    with pytest.raises(OSError):
        adapter.fetch(act)
    assert seen[-1] == "https://www.al.sp.gov.br/norma/8716"


def test_colliding_inventory_keys_survive_single_capture_failure(monkeypatch):
    from copy import deepcopy
    from xml.etree import ElementTree as ET
    manifest = yaml.safe_load((OVERLAY / "manifests/sp_estadual.yaml").read_text())
    tree = ET.fromstring((RAW / "alesp_normas_excerpt.xml").read_bytes())
    row = next(item for item in tree if item.findtext("idNorma") == "2035")
    duplicate = deepcopy(row)
    duplicate.find("idNorma").text = "34567"
    duplicate.find("urlFicha").text = "https://www.al.sp.gov.br/norma/34567"
    tree = ET.Element("normas")
    tree.extend([duplicate, row])
    xml = ET.tostring(tree)
    adapter = sp_estadual.StateAdapter(manifest, inventory_bytes=xml)
    expected = {item["id_norma"]: item["id"] for item in adapter.inventory().documents}
    manifest["index_count_query"]["full_text_acts"]["34567"] = duplicate.findtext("urlFicha")
    def retrieve(url, **kwargs):
        if url.endswith("/34567"):
            raise OSError("no capture")
        return (RAW / "lc944_2003.html").read_bytes()
    monkeypatch.setattr(sp_estadual.alesp, "_fetch_cached_or_remote", retrieve)
    result = sp_estadual.alesp.parse_alesp_normas_xml(xml, manifest, source_url=manifest["url"])
    assert [item.id for item in result.failures] == [expected["34567"]]
    assert [item["id"] for item in result.documents] == [expected["2035"]]


def test_capture_replays_history_on_fresh_adapter_without_network(monkeypatch):
    manifest = yaml.safe_load((OVERLAY / "manifests/sp_estadual.yaml").read_text())
    xml = (RAW / "alesp_normas_excerpt.xml").read_bytes()
    adapter = sp_estadual.StateAdapter(manifest, inventory_bytes=xml)
    older = next(row for row in adapter.inventory().documents if row["id_norma"] == "8716")
    selected = manifest["index_count_query"]["full_text_acts"]
    bodies = {selected["8716"]: RAW / "lc863_1999_versioned.html", selected["2035"]: RAW / "lc944_2003.html"}
    monkeypatch.setattr(sp_estadual.alesp, "_fetch_cached_or_remote", lambda url, **kw: bodies[url].read_bytes())
    capture = adapter.fetch(older)
    monkeypatch.setattr(sp_estadual.alesp, "_fetch_cached_or_remote", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("unexpected network")))
    replay = sp_estadual.StateAdapter(manifest).parse(capture)
    article = next(a for a in replay["articles"] if a["number"] == "6")
    assert article["versions"][1]["effective_from"] == "2003-07-27"


def test_ambiguous_legal_heading_requires_publisher_record_identity(monkeypatch):
    import pytest
    from overlay.ingest.core.state_adapter import StateCapture
    manifest = yaml.safe_load((OVERLAY / "manifests/sp_estadual.yaml").read_text())
    adapter = sp_estadual.StateAdapter(manifest, inventory_bytes=(RAW / "alesp_normas_excerpt.xml").read_bytes(), selected_urls={})
    row = next(item for item in adapter.inventory().documents if item["id_norma"] == "2035")
    act = dict(row, id="urn:jl:sp_estadual:lei.complementar:2003-06-26;2035")
    body = (RAW / "lc944_2003.html").read_bytes()
    url = "https://www.al.sp.gov.br/repositorio/legislacao/lei.complementar/2003/lei.complementar-944-26.06.2003.html"
    def capture(contents):
        return StateCapture(act, url, contents, act["fetched_at"])
    with pytest.raises(ValueError, match="record identity"):
        adapter.parse(capture(body))
    link = b'<a href="https://www.al.sp.gov.br/norma/2035">Ficha informativa</a>'
    assert adapter.parse(capture(body + link))["id"] == act["id"]


def test_adapter_conformance_on_signed_annex_table_and_repeal():
    import gzip
    import json
    from overlay.ingest.core.state_adapter import StateCapture
    from overlay.ingest.core.tests.state_conformance import check_publisher_capture
    from overlay.ingest.core.runner import IncompleteInventoryError
    import pytest

    adapter = sp_estadual.StateAdapter({}, selected_urls={})
    receipts = {r["file"]: r for r in json.loads((RAW / "s2/captures.json").read_bytes())}
    def captured(name, kind, number, date, publisher_id):
        receipt = receipts[name]
        info = {"id": f"urn:lex:br;sao.paulo:estadual:{kind}:{date};{number}",
                "doc_type": kind, "date": date, "number": number, "id_norma": publisher_id,
                "title": "", "text": "Ficha legislativa", "source_situation": "1",
                "source_url": receipt["source_url"], "status": "in_force",
                "capture": {"sha256": receipt["sha256"]}}
        raw = gzip.decompress((RAW / "s2" / name).read_bytes())
        return StateCapture(info, receipt["source_url"], raw, "2026-12-05T00:00:00Z")
    decree = captured("decreto-65846.html.gz", "decreto", "65846", "2021-07-02", "198965")
    check_publisher_capture(adapter, decree, digest=receipts["decreto-65846.html.gz"]["sha256"],
                            article_contains={"ANEXO I": "PROCESSO", "ANEXO II": "PROCESSO"})
    ato = captured("ato-115.html.gz", "ato.do.presidente", "115", "2024-11-13", "210214")
    check_publisher_capture(adapter, ato, digest=receipts["ato-115.html.gz"]["sha256"],
                            body_contains=("Vitão do Cachorrão", "REPUBLICANOS"))
    damaged = captured("lc-1193.html.gz", "lei.complementar", "1193", "2013-01-02", "169111")
    with pytest.raises(IncompleteInventoryError, match="unclosed deletion"):
        adapter.parse(damaged)
    info = dict(decree.act, id="urn:lex:br;sao.paulo:estadual:lei:1989-03-01;6374",
                doc_type="lei", date="1989-03-01", number="6374", id_norma="25030",
                source_url="https://www.al.sp.gov.br/norma/25030")
    raw = (RAW / "eval-6374.html").read_bytes()
    citation = StateCapture(info, "https://www.al.sp.gov.br/repositorio/legislacao/lei/1989/lei-6374-01.03.1989.html",
                            raw, decree.fetched_at)
    check_publisher_capture(adapter, citation, digest="5a55d47c42b8dff5368b47869e6ad7ba533e2a0b89a62e07c75e61063c37c2ea", revoked=("29",), surviving=("19", "2"))


def test_publisher_ficha_and_distinct_amenders_cannot_be_overwritten(monkeypatch):
    import pytest
    from dataclasses import replace
    from overlay.ingest.core.state_adapter import StateCapture
    manifest = yaml.safe_load((OVERLAY / "manifests/sp_estadual.yaml").read_text())
    adapter = sp_estadual.StateAdapter(manifest, inventory_bytes=(RAW / "alesp_normas_excerpt.xml").read_bytes())
    rows = {act["id_norma"]: act for act in adapter.inventory().documents}
    urls = manifest["index_count_query"]["full_text_acts"]
    amendment = StateCapture(rows["2035"], urls["2035"], (RAW / "lc944_2003.html").read_bytes(), rows["2035"]["fetched_at"])
    wrong = b'<a href="https://www.al.sp.gov.br/norma/34567">Ficha informativa</a>'
    with pytest.raises(ValueError, match="record identity"):
        adapter.parse(replace(amendment, content=wrong + amendment.content))
    other = replace(amendment, act=dict(rows["2035"], id_norma="34567", id="urn:jl:sp_estadual:lei.complementar:2003-06-26;34567"), url="https://www.al.sp.gov.br/norma/34567")
    original = StateCapture(rows["8716"], urls["8716"], (RAW / "lc863_1999_versioned.html").read_bytes(), rows["8716"]["fetched_at"])
    for order in ((amendment, other), (other, amendment)):
        doc = adapter.parse(replace(original, dependencies=order))
        article = next(a for a in doc["articles"] if a["number"] == "6")
        assert all(not v.get("amended_by", "").endswith(";34567") for v in article.get("versions", []))
