"""Replay an independently collected HAR 1.2 from a trusted recording client.

Store one network GET per <archive>/{rj,pr,ac,federal}/<publisher-id>.har, with the SHA-256
of the decoded response entity in the adjacent <publisher-id>.sha256 file.
Export the entity losslessly as base64, retain request/response headers, Date,
network timings and server IP, and disable caches during capture. A receipt is
a recording-client attestation, not a publisher signature. Never construct HARs
from acquisition blobs. Frozen inputs come only from the historical baseline.
"""

import base64
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import gzip
from hashlib import sha256
from ipaddress import ip_address
import json
from math import isfinite
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from overlay.ci.q1_compare_text import text_hash
from overlay.ingest.parsers.federal.official_sources import (
    _decode_publication, _parse_pt_date_parts, parse_camara_html_document,
)
from overlay.ingest.parsers.pr_estadual.parser import Inputs, extract as pr_extract
from overlay.ingest.parsers.rj_estadual.parser import extract as rj_extract
from overlay.ingest.parsers.state_act_capture import plain

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/raw"
HOSTS = {"rj": "alerjln1.alerj.rj.gov.br", "pr": "www.legislacao.pr.gov.br"}


def _time(value):
    timestamp = datetime.fromisoformat(value)
    if timestamp.utcoffset() is None:
        raise ValueError("observation needs timezone-aware timestamps")
    return timestamp


def _headers(items):
    headers = {}
    for item in items:
        name = item["name"].lower()
        headers.setdefault(name, []).append(item["value"])
    return headers


def verify_network_get(entry, url, frozen, since, until, media_type):
    """Verify a trusted HAR entry and return capture time and decoded entity bytes."""
    request, response = entry["request"], entry["response"]
    if (request["url"] != url or request["method"] != "GET" or request.get("postData")
            or response["status"] != 200 or response["redirectURL"]):
        raise ValueError("expected an independent direct GET of the frozen act URL")
    cache_keys = ("_fromCache", "_fromDiskCache", "_fromMemoryCache", "_fromServiceWorker",
                  "_servedFromCache", "_fetchedViaServiceWorker", "_wasFetchedViaServiceWorker")
    req_headers, headers = _headers(request["headers"]), _headers(response["headers"])
    if (entry["cache"] or any(side.get(k) for side in (entry, response) for k in cache_keys)
            or any(k.startswith("if-") for k in req_headers) or "range" in req_headers
            or any(value.strip() != "0" for value in headers.get("age", []))
            or any(re.search(r"\b(?:hit|revalidated|stale)\b", v, re.I)
                   for k in ("cf-cache-status", "x-cache", "x-cache-status", "cache-status")
                   for v in headers.get(k, []))):
        raise ValueError("cached or conditional observations are ineligible")
    ip_address(entry["serverIPAddress"])
    timings = [entry["timings"][key] for key in ("send", "wait", "receive")]
    if any(not isfinite(t) or t < 0 for t in [entry["time"], *timings]) or sum(timings) <= 0:
        raise ValueError("missing network request timing")
    started = _time(entry["startedDateTime"])
    completed = started + timedelta(milliseconds=entry["time"])
    if len(headers.get("date", [])) != 1:
        raise ValueError("missing or ambiguous publisher HTTP Date")
    server = parsedate_to_datetime(headers["date"][0])
    if (not frozen < started <= completed <= datetime.now(timezone.utc) or not since <= started <= completed <= until
            or server.utcoffset() is None or not frozen < server <= until or server < since
            or not started - timedelta(minutes=5) <= server <= completed + timedelta(seconds=1)):
        raise ValueError("network response outside independent observation window")
    content = response["content"]
    media = headers.get("content-type", [])
    if (len(media) != 1 or media[0].partition(";")[0].strip().lower() != media_type
            or content["mimeType"].partition(";")[0].strip().lower() != media_type
            or content.get("encoding") != "base64"):
        raise ValueError("expected losslessly archived publisher content")
    body = base64.b64decode(content["text"], validate=True)
    if len(body) != content["size"]:
        raise ValueError("incomplete HAR response entity")
    return completed, body


def _act_view(source, uid, url, body, doc):
    location = urlsplit(url)
    if location.scheme != "https" or location.netloc != HOSTS[source] or location.fragment:
        raise ValueError("expected official act URL")
    if source == "pr":
        query = parse_qs(location.query, strict_parsing=True, keep_blank_values=True)
        if (location.path != "/legislacao/exibirAto.do" or query.get("codAto") != [uid]
                or query.get("action") != ["iniciarProcesso"]
                or set(query) - {"codAto", "codItemAto", "action"}):
            raise ValueError("wrong Paraná act URL")
        html = body.decode("utf-8")
        form = re.search(r'<form\b[^>]*\bid="exibirAtoForm"[^>]*>(.*?)</form>', html, re.I | re.S)
        inputs = Inputs()
        if form:
            inputs.feed(form[1])
        editions = re.findall(r"<b>\s*(Alterado|Compilado|Original)\s*</b>", html, re.I)
        if inputs.values.get("codAto") != uid or len(editions) != 1:
            raise ValueError("ambiguous Paraná body identity or edition")
        edition = editions[0].lower()
        title, number, signed, articles, _, text = pr_extract(body)
        end = re.search(r"(?:Palácio do Governo|Curitiba,|Palácio Iguaçu)\b.*", plain(form[1]), re.I)
        if not end or not re.search(r"(Governador|Governadora|Presidente)\s+d[oa]\s+", end[0], re.I):
            raise ValueError("missing Paraná dateline or signature")
    else:
        if (not re.fullmatch(r"/contlei\.nsf/[a-f0-9]{32}/" + uid, location.path, re.I)
                or location.query.lower() not in ("", "opendocument")):
            raise ValueError("wrong ALERJ act URL")
        html = body.decode("cp1252")
        section = re.search(r'<a\s+name="_Section1"\s*></a>\s*<a href="([^"]+)"', html, re.I)
        if not section or urlsplit(section[1]).path.lower() != location.path.lower():
            raise ValueError("wrong ALERJ text section identity")
        title, number, signed, articles, situation, text = rj_extract(body)
        if not situation:
            raise ValueError("missing ALERJ Texto da Lei section label")
        edition = "Texto da Lei"
    heading_number = re.search(r"\d[\d.]*", title)
    heading_date = re.search(r"(\d{1,2})[º°]?\s+de\s+(\w+)\s+de\s+(\d{4})\b", title, re.I)
    if (not heading_number or heading_number[0].replace(".", "") != number or not heading_date
            or str(_parse_pt_date_parts(*heading_date.groups())) != signed
            or (number, signed) != (doc["number"], doc["date"])
            or not articles or len({a["number"] for a in articles}) != len(articles) or not text.strip()):
        raise ValueError("act heading, text, date or number differs from the baseline identity")
    return edition, text


def _frozen_body(source, uid, digest, archive):
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("invalid frozen digest")
    # Additional historical snapshots may supply their pinned raw bytes here.
    path = archive / "baseline" / digest
    if path.exists():
        raw = path.read_bytes()
    else:
        directory = FIXTURES / (source + "_estadual")
        if source == "pr":
            path = directory / "lei_22058_2024.html.gz"
        else:
            path = directory / "1975/blobs" / (digest + ".gz")
            if not path.exists():
                path = directory / "lei_10387_2024.html.gz"
        raw = gzip.decompress(path.read_bytes())
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"historical act bytes unavailable for {uid}")
    return raw


def _unchanged_edition(source, uid, doc, digest, body):
    """The caller has verified the frozen extraction. Require its exact act-bound bytes."""
    capture = doc["capture"]
    if (doc["availability"] != "full_text" or not doc["text"].strip()
            or not str(doc["number"]).strip() or date.fromisoformat(doc["date"]).isoformat() != doc["date"]):
        raise ValueError("missing verified historical act text or identity")
    if digest != capture["sha256"]:
        raise ValueError("changed publication bytes require an independent source-specific extraction")
    url = doc["source_url"]
    if source == "federal":
        if (doc["source_id"] != "federal"
                or not re.fullmatch(rf"https://legis\.senado\.leg\.br/norma/{uid}/publicacao/[0-9]+", url)
                or capture["role"] not in ("original_text", "consolidated_text")
                or doc["consolidated"] is not (capture["role"] == "consolidated_text")
                or not doc["id"].endswith(":" + doc["date"] + ";" + str(doc["number"]))):
            raise ValueError("federal publication differs from the historical act and edition")
        parsed = parse_camara_html_document(_decode_publication(body), {}, source_url=url)
        if (parsed["number"], parsed["date"]) != (doc["number"], doc["date"]) or not parsed["articles"]:
            raise ValueError("fresh federal publication identity differs from the frozen act")
        return capture["role"], parsed["text"]
    else:
        if (doc["source_id"] != "ac_estadual" or doc["id"] != "urn:jl:ac_estadual:sapl:" + uid
                or str(doc["publisher_record"]["id"]) != uid or capture["role"] != "original_text"
                or url != doc["publisher_record"]["texto_integral"].replace("http://", "https://", 1)
                or not re.fullmatch(rf"https://sapl\.al\.ac\.leg\.br/media/sapl/public/normajuridica/"
                                    rf"[0-9]{{4}}/{uid}/[^/?#]+\.pdf", url)):
            raise ValueError("SAPL original text differs from the historical act")
    from overlay.ingest.parsers.sapl.records import ACRE_PDF_SHA256, ACRE_TRANSCRIPT, ACRE_TEXT_SHA256
    transcript = ACRE_TRANSCRIPT.read_bytes()
    if (uid != "2508" or digest != ACRE_PDF_SHA256 or sha256(transcript).hexdigest() != ACRE_TEXT_SHA256
            or doc["date"] != "2006-04-20" or str(doc["number"]) != "55"):
        raise ValueError("missing reviewed transcription for SAPL facsimile")
    return capture["role"], transcript.decode().strip()


def verify(source, qualified_id, doc, archive: Path, since: datetime, until: datetime):
    """Return verified evidence or None for an absent receipt/ineligible baseline."""
    prefixes = {"federal": "federal_senate", "ac": "urn:jl:ac_estadual:sapl",
                "rj": "rj_estadual", "pr": "pr_estadual"}
    if source not in prefixes or not doc:
        return None
    prefix, _, uid = qualified_id.rpartition(":")
    if prefix != prefixes[source] or not re.fullmatch(r"[a-f0-9]{32}" if source == "rj" else r"[0-9]+", uid):
        raise ValueError("invalid qualified publisher ID")
    receipt = archive / source / (uid + ".har")
    if source == "ac" and (archive / source / f"{uid}.json").is_file():
        if receipt.exists():
            raise ValueError("multiple independent observations for this act in one archive")
        from overlay.ci.q1_ac_observation import verify_ac
        return verify_ac(qualified_id, doc, archive, since, until)
    if not receipt.exists():
        return None
    try:
        capture = doc["capture"]
        metadata = source == "pr" and doc["availability"] == "metadata_only"
        url = doc["source_url"]
        if metadata:
            listing = urlsplit(url)
            if (str(doc["publisher_id"]) != uid or capture["role"] != "inventory"
                    or listing.scheme != "https" or listing.netloc != HOSTS["pr"]
                    or listing.path != "/legislacao/listarAtosAno.do"):
                raise ValueError("expected the frozen Paraná inventory record")
            url = f"https://{HOSTS['pr']}/legislacao/exibirAto.do?action=iniciarProcesso&codAto={uid}"
        elif doc["availability"] != "full_text":
            return None
        frozen = max(_time(doc["fetched_at"]), _time(capture["retrieved_at"]))
        raw_har = receipt.read_bytes()
        log = json.loads(raw_har)["log"]
        if log["version"] != "1.2" or len(log["entries"]) != 1:
            raise ValueError("expected one independent HAR 1.2 observation")
        media = "application/pdf" if source == "ac" else "text/html"
        retrieved, body = verify_network_get(log["entries"][0], url, frozen, since, until, media)
        digest = sha256(body).hexdigest()
        if digest != receipt.with_suffix(".sha256").read_text().strip():
            raise ValueError("observation body digest mismatch")
        if source in ("federal", "ac"):
            edition, text = _unchanged_edition(source, uid, doc, digest, body)
        else:
            if (doc["source_id"] != prefixes[source] or doc["doc_type"] != "lei"
                    or doc["consolidated"] is not False
                    or (not metadata and (capture["role"] != "act_record" or not doc["text"].strip()))):
                raise ValueError("ineligible historical baseline")
            edition, text = _act_view(source, uid, url, body, doc)
            if not metadata:
                baseline = _frozen_body(source, uid, capture["sha256"], archive)
                old_edition, _ = _act_view(source, uid, url, baseline, doc)
                if old_edition != edition:
                    raise ValueError("publisher edition differs from the historical baseline")
    except (KeyError, IndexError, TypeError, OSError, OverflowError) as exc:
        raise ValueError(f"incomplete observation for {qualified_id}") from exc
    return dict(url=url, retrieved_at=retrieved.isoformat(), body_sha256=digest,
                normalized_sha256=text_hash(text), edition=edition, har_sha256=sha256(raw_har).hexdigest())
