"""Synthetic transport envelopes exercise the verifier with real publisher HTML."""
import base64
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path

import pytest

from overlay.ci.q1_compare_text import text_hash
from overlay.ci.q1_observation import verify
from overlay.ingest.parsers.pr_estadual.parser import extract as extract_pr
from overlay.ingest.parsers.rj_estadual.parser import extract as extract_rj

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures/raw"
START = datetime(2026, 12, 6, tzinfo=timezone.utc)
END = datetime(2026, 12, 7, tzinfo=timezone.utc)
SOURCES = {
    "pr": ("331114", "lei_22058_2024.html.gz", extract_pr,
           "https://www.legislacao.pr.gov.br/legislacao/exibirAto.do?action=iniciarProcesso&codAto=331114&codItemAto=2094597"),
    "rj": ("b9743798cdbd663203258b2b00639e8e", "lei_10387_2024.html.gz", extract_rj,
           "https://alerjln1.alerj.rj.gov.br/contlei.nsf/c8aa0900025feef6032564ec0060dfff/b9743798cdbd663203258b2b00639e8e"),
}


@pytest.fixture(autouse=True)
def observation_clock(monkeypatch):
    class HistoricalClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 1, 1, tzinfo=timezone.utc).astimezone(tz)
    monkeypatch.setattr("overlay.ci.q1_observation.datetime", HistoricalClock)


def example(source):
    uid, filename, extract, url = SOURCES[source]
    body = gzip.decompress((FIXTURES / (source + "_estadual") / filename).read_bytes())
    _, number, date, _, _, text = extract(body)
    stamp = "2026-12-06T04:33:48+00:00"
    doc = dict(source_id=source + "_estadual", number=number, date=date, text=text, doc_type="lei",
               availability="full_text", source_url=url, fetched_at=stamp, consolidated=False,
               capture=dict(sha256=sha256(body).hexdigest(), retrieved_at=stamp, role="act_record"))
    entry = {
        "startedDateTime": "2026-12-06T05:01:01.000Z", "time": 150.0, "cache": {},
        "serverIPAddress": "192.0.2.2", "timings": {"send": 1, "wait": 148, "receive": 1},
        "request": {"url": url, "method": "GET", "headers": []},
        "response": {"status": 200, "redirectURL": "", "content": {
            "mimeType": "text/html", "encoding": "base64", "size": len(body),
            "text": base64.b64encode(body).decode("ascii")},
            "headers": [{"name": "Date", "value": "Sun, 06 Dec 2026 05:01:01 GMT"},
                        {"name": "Content-Type", "value": "text/html"}]},
    }
    return uid, doc, entry


def store(tmp_path, source, uid, entry):
    directory = tmp_path / source
    directory.mkdir(exist_ok=True)
    path = directory / (uid + ".har")
    body = base64.b64decode(entry["response"]["content"]["text"])
    path.write_text(json.dumps({"log": {"version": "1.2", "entries": [entry]}}))
    path.with_suffix(".sha256").write_text(sha256(body).hexdigest() + "\n")
    return source + "_estadual:" + uid


@pytest.mark.parametrize("source", ["rj", "pr"])
def test_historical_body_can_match_an_independently_observed_response(tmp_path, source):
    uid, doc, entry = example(source)
    key = store(tmp_path, source, uid, entry)
    result = verify(source, key, doc, tmp_path, START, END)
    assert result["normalized_sha256"] == text_hash(doc["text"])
    assert result["body_sha256"] == doc["capture"]["sha256"]
    assert result["url"] == doc["source_url"]


@pytest.mark.parametrize("mode", [
    "POST", "status", "cache", "service_worker", "conditional", "old_date", "old_request",
    "old_baseline", "wrong_url", "wrong_id", "wrong_date", "compilado", "bad_digest", "wrong_number",
])
def test_refuses_unbound_or_cached_observations(tmp_path, mode):
    uid, doc, entry = example("pr")
    response = entry["response"]
    if mode == "POST":
        entry["request"]["method"] = "POST"
    elif mode == "status":
        response["status"] = 304
    elif mode == "cache":
        entry["_fromDiskCache"] = True
    elif mode == "service_worker":
        response["_fromServiceWorker"] = True
    elif mode == "conditional":
        entry["request"]["headers"].append(dict(name="If-None-Match", value='"old"'))
    elif mode == "old_date":
        response["headers"][0]["value"] = "Sun, 06 Dec 2026 01:01:01 GMT"
    elif mode == "old_request":
        entry["startedDateTime"] = "2026-12-06T00:00:00Z"
    elif mode == "old_baseline":
        doc["capture"]["retrieved_at"] = "2026-12-07T23:00:00Z"
    elif mode == "wrong_url":
        entry["request"]["url"] += "&tipoVisualizacao=compilado"
    elif mode == "wrong_date":
        doc["date"] = "2024-07-19"
    elif mode in ("wrong_id", "compilado", "wrong_number"):
        content = response["content"]
        before, after = {
            "wrong_id": (b'name="codAto" value="331114"', b'name="codAto" value="331113"'),
            "compilado": (b"<b>Alterado</b>", b"<b>Compilado</b>"),
            "wrong_number": (b"Lei 22.058 -", b"Lei 22.059 -"),
        }[mode]
        raw = base64.b64decode(content["text"])
        assert before in raw
        raw = raw.replace(before, after)
        content.update(text=base64.b64encode(raw).decode("ascii"), size=len(raw))
    key = store(tmp_path, "pr", uid, entry)
    if mode == "bad_digest":
        (tmp_path / "pr" / (uid + ".sha256")).write_text("0" * 64 + "\n")
    with pytest.raises(ValueError):
        verify("pr", key, doc, tmp_path, START, END)


def test_missing_evidence_stays_missing(tmp_path):
    uid, doc, _ = example("pr")
    assert verify("pr", "pr_estadual:" + uid, doc, tmp_path, START, END) is None


def test_fresh_parana_text_when_frozen_catalog_only_has_metadata(tmp_path):
    uid, doc, entry = example("pr")
    doc.update(publisher_id=uid, text="", availability="metadata_only", source_url=(
        "https://www.legislacao.pr.gov.br/legislacao/listarAtosAno.do?action=listar&ano=2024"))
    doc["capture"]["role"] = "inventory"
    entry["request"]["url"] = SOURCES["pr"][3].split("&codItemAto=")[0]
    key = store(tmp_path, "pr", uid, entry)
    result = verify("pr", key, doc, tmp_path, START, END)
    assert result["normalized_sha256"] == text_hash(example("pr")[1]["text"])
    assert result["edition"] == "alterado"
    doc["publisher_id"] = "331113"
    with pytest.raises(ValueError):
        verify("pr", key, doc, tmp_path, START, END)


def test_federal_only_reuses_verified_extraction_after_new_get_of_exact_edition(tmp_path):
    from zipfile import ZipFile
    data = FIXTURES.parents[1] / "inventories/federal/senate/acquisition-captures.zip"
    with ZipFile(data) as archive:
        name = "senado_pub_549954_34619932.html"
        raw = archive.read(name)
    _, _, uid, pub = name.removesuffix(".html").split("_")
    url = f"https://legis.senado.leg.br/norma/{uid}/publicacao/{pub}"
    _, doc, entry = example("pr")
    doc.update(id="urn:lex:br:federal:lei:1990-09-11;8078", source_url=url, source_id="federal",
               date="1990-09-11", number="8078", consolidated=True)
    doc["capture"].update(role="consolidated_text", sha256=sha256(raw).hexdigest(), media_type="text/html")
    entry["request"]["url"] = url
    content = entry["response"]["content"]
    content.update(size=len(raw), text=base64.b64encode(raw).decode())
    store(tmp_path, "federal", uid, entry)
    key = "federal_senate:" + uid
    result = verify("federal", key, doc, tmp_path, START, END)
    assert result["edition"] == "consolidated_text"
    # An unrelated baseline text must not be blindly copied as fresh.
    assert result["normalized_sha256"] != text_hash(doc["text"])
    doc.update(date="1990-09-10", id="urn:lex:br:federal:lei:1990-09-10;8078")
    with pytest.raises(ValueError, match="identity"):
        verify("federal", key, doc, tmp_path, START, END)
    doc.update(date="1990-09-11", id="urn:lex:br:federal:lei:1990-09-11;8078")
    content.update(size=len(raw) + 1, text=base64.b64encode(raw + b"x").decode())
    store(tmp_path, "federal", uid, entry)
    with pytest.raises(ValueError, match="changed"):
        verify("federal", key, doc, tmp_path, START, END)


def test_future_get_refused_even_if_window_includes_it(tmp_path):
    uid, doc, entry = example("pr")
    entry["startedDateTime"] = "2099-12-06T05:01:01Z"
    entry["response"]["headers"][0]["value"] = "Sun, 06 Dec 2099 05:01:01 GMT"
    key = store(tmp_path, "pr", uid, entry)
    with pytest.raises(ValueError):
        verify("pr", key, doc, tmp_path, START, datetime(2100, 1, 1, tzinfo=timezone.utc))

def test_refuses_truncated_parana_body_with_valid_identity(tmp_path):
    uid, doc, entry = example("pr")
    content = entry["response"]["content"]
    raw = base64.b64decode(content["text"])
    first = raw.index(b'<b class="labelAto">Art. 2')
    end = raw.index(b"</form>", first)
    raw = raw[:first] + raw[end:]
    content.update(size=len(raw), text=base64.b64encode(raw).decode())
    key = store(tmp_path, "pr", uid, entry)
    with pytest.raises(ValueError, match="signature"):
        verify("pr", key, doc, tmp_path, START, END)


def test_acre_dated_get_needs_prior_timestamp_and_pinned_facsimile(tmp_path):
    from overlay.ingest.parsers.sapl.records import ACRE_PDF, ACRE_PDF_SHA256, ACRE_TRANSCRIPT

    _, doc, entry = example("pr")
    url = "https://sapl.al.ac.leg.br/media/sapl/public/normajuridica/2006/2508/2508_texto_integral.pdf"
    key = "urn:jl:ac_estadual:sapl:2508"
    doc.update(id=key, source_id="ac_estadual", source_url=url, number="55", date="2006-04-20",
               publisher_record=dict(id=2508, texto_integral=url), text=ACRE_TRANSCRIPT.read_text())
    doc["capture"].update(role="original_text", sha256=ACRE_PDF_SHA256)
    entry["request"]["url"] = url
    raw = ACRE_PDF.read_bytes()
    response = entry["response"]
    response["headers"][1]["value"] = "application/pdf"
    response["content"].update(size=len(raw), text=base64.b64encode(raw).decode(), mimeType="application/pdf")
    store(tmp_path, "ac", "2508", entry)
    result = verify("ac", key, doc, tmp_path, START, END)
    assert result["normalized_sha256"] == text_hash(ACRE_TRANSCRIPT.read_text())
    doc["capture"]["retrieved_at"] = "unrecorded"
    with pytest.raises(ValueError):
        verify("ac", key, doc, tmp_path, START, END)


def test_fresh_state_change_is_parsed_and_not_copied_from_frozen_doc(tmp_path):
    uid, doc, entry = example("pr")
    content = entry["response"]["content"]
    raw = base64.b64decode(content["text"])
    changed = raw.replace(b"Defesa Civil", b"Defesa Municipal")
    assert changed != raw
    content.update(size=len(changed), text=base64.b64encode(changed).decode())
    key = store(tmp_path, "pr", uid, entry)
    result = verify("pr", key, doc, tmp_path, START, END)
    assert result["normalized_sha256"] == text_hash(doc["text"].replace("Defesa Civil", "Defesa Municipal"))
    assert result["normalized_sha256"] != text_hash(doc["text"])
