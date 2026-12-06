"""Replay the pilot's pinned publications without invoking a network-capable fetcher."""
from datetime import datetime
from functools import cache as memoize
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import yaml

from . import official_sources as sources
from .senate_acquisition import CAMARA_ORIGINAL, DATA
from .senate_inventory import documents

ROOT = Path(__file__).resolve().parents[4]
EDITION_ROLES = {"PUB": "original", "ATMVACD": "compiled", "ATMVA": "compiled", "REP": "republication"}
SENATE_URL = re.compile(r"https://legis\.senado\.leg\.br/norma/(\d+)/publicacao/(\d+)")


def _digest(raw):
    return sha256(raw).hexdigest()


def _filename(url):
    if match := SENATE_URL.fullmatch(url):
        return "senado_pub_%s_%s.html" % match.groups()
    if url.startswith("https://www2.camara.leg.br/legin/fed/"):
        return f"camara_{_digest(url.encode())[:16]}.html"
    raise ValueError(f"Unsupported publication URL {url}")


def _read(locator, cache):
    if locator["collection"] == "f2":
        with ZipFile(DATA / "acquisition-captures.zip") as archive:
            return archive.read(locator["file"])
    if locator["collection"] == "fixture":
        return (ROOT / locator["file"]).read_bytes()
    return (cache / locator["file"]).read_bytes()


def _publication_body(raw, url):
    html = sources._decode_publication(raw)
    if url in CAMARA_ORIGINAL.values():
        # The archived Câmara portal uses double BRs between statutory paragraphs
        # and does not close its outer HTML. The publisher closes the act body
        # before a separate footer. This is the F2 edition of the original CDC.
        body = re.search(r'<div class="texto">(.*?)</div>', html, re.S)
        if not body or 'class="rodapeTexto"' not in html[body.end():]:
            raise ValueError("Incomplete Câmara statutory body")
        return re.sub(r'(?:<br\s*/?>\s*){2,}', '</p><p>', body[1], flags=re.I)
    return html


def publication_html(doc, cache):
    """Reopen the bytes named by an edition and verify its digest before use."""
    raw = _read(doc["edition_capture"], cache)
    if _digest(raw) != doc["capture"]["sha256"]:
        raise ValueError(f"Publication digest mismatch for {doc['source_url']}")
    return _publication_body(raw, doc["source_url"])


@memoize
def _camara_fixtures():
    records = {}
    registry = yaml.safe_load((ROOT / "overlay/fixtures/captures.yaml").read_bytes())
    for entry in registry["captures"]:
        url = entry["url"]
        if entry["media_type"] != "text/html" or not url.startswith("https://www2.camara.leg.br/legin/fed/"):
            continue
        raw = (ROOT / entry["path"]).read_bytes()
        if _digest(raw) != entry["sha256"]:
            raise ValueError(f"Invalid fixture digest for {url}")
        doc = sources.parse_camara_html_document(raw, {}, source_url=url, fetched_at=entry["fetched_at"])
        if entry["role"] == "consolidated_text" and doc["consolidated"]:
            role = "compiled"
        elif "republicacao" in url:
            role = "republication"
        else:
            continue
        records.setdefault(doc["id"], []).append((url, role, entry))
    return records


def replay_record(baseline, cache):
    """Return the primary document, each captured edition, and its local evidence.

    The baseline fixes the observation date and the primary publication for the
    comparison. XML supplies Senate identity, publication links and history.
    Missing editions are evidence gaps, never substitutes for the baseline body.
    """
    urn = baseline["id"]
    filename = f"senado_urn_{_digest(urn.encode())[:16]}.xml"
    xml = (cache / filename).read_bytes()
    acts = documents(xml, "DetalheDocumento")
    if len(acts) != 1:
        raise ValueError(f"Expected one detail document for {urn}")
    act = acts[0]
    uid = act.get("id", "")
    identity = act.find("identificacao")
    if identity is None or not re.fullmatch("[0-9]+", uid):
        raise ValueError(f"Invalid Senate identity for {urn}")
    linked = parse_qs(urlsplit(identity.findtext("urlDocumento", "")).query).get("urn")
    number = identity.findtext("numero")
    signed = datetime.strptime(identity.findtext("dataassinatura", ""), "%d/%m/%Y").date()
    if linked != [urn] or str(signed) != baseline["date"] or (number and number != baseline["number"]):
        raise ValueError(f"Senate identity differs from baseline for {urn}")

    evidence = {
        "senate_type": identity.findtext("tipo"), "senate_id": uid,
        "detail": {"file": filename, "sha256": _digest(xml), "url": sources.SENADO_URN_URL.format(urn=urn)},
        "uncaptured_publications": [],
    }
    primary_url = baseline["source_url"]
    editions = {}
    manifest = {key: baseline[key] for key in ("source_id", "jurisdiction")}
    manifest["licence_note"] = baseline["licence"]

    def add(url, role, locator, observed=None, expected_digest=None):
        raw = _read(locator, cache)
        if expected_digest is not None and _digest(raw) != expected_digest:
            raise ValueError(f"Archived edition digest mismatch for {url}")
        if url == primary_url and (_digest(raw) != baseline["capture"]["sha256"]
                                   or baseline["capture"]["media_type"] != "text/html"):
            raise ValueError(f"Baseline publication digest mismatch for {urn}")
        if url.startswith("https://www2.camara.leg.br/"):
            heading = sources.parse_camara_html_document(
                sources._decode_publication(raw), manifest, source_url=url, fetched_at=baseline["fetched_at"]
            )
            if heading["id"] != urn:
                raise ValueError(f"Câmara publication identity differs for {urn}")
        doc = sources.parse_senado_document(
            {"urn": urn, "url": url, "senado_xml": xml, "fetched_at": observed or baseline["fetched_at"]},
            manifest, html_override=_publication_body(raw, url), consolidated_override=role == "compiled",
            capture_bytes=raw, capture_media_type="text/html",
            capture_role={"compiled": "consolidated_text", "original": "original_text",
                          "republication": "act_record"}[role],
        )
        doc.update(edition_role=role, edition_capture=locator)
        if url == primary_url:
            doc["status_evidence"]["observation_date"] = baseline["fetched_at"][:10]
        else:
            # The XML describes the act as observed in the pilot. It cannot
            # establish the act's status as of a different historical edition.
            doc.pop("status_evidence")
            doc.pop("act_history")
            doc["status"] = "unknown"
            if observed is None:
                # Alternate bodies are evidence sidecars. Only the primary
                # normalized record carries the baseline retrieval timestamp.
                doc.pop("fetched_at")
                doc["capture"].pop("retrieved_at")
        if "discovery" in baseline:
            doc["discovery"] = baseline["discovery"]
        editions[url] = doc

    for pub in act.findall("publicacoes/publicacao"):
        kind, binary = pub.findtext("tipo"), pub.findtext("idBinario")
        if kind not in EDITION_ROLES:
            continue  # The parser retains the entire publication catalogue under status_evidence.
        if binary and not re.fullmatch("[0-9]+", binary):
            raise ValueError(f"Invalid publication ID for {urn}")
        url = sources.SENADO_PUB_URL.format(doc_id=uid, id_binario=binary) if binary else None
        if url and (cache / _filename(url)).is_file():
            if url in editions:
                raise ValueError(f"Ambiguous publication role for {url}")
            add(url, EDITION_ROLES[kind], {"collection": "pilot", "file": _filename(url)})
        else:
            evidence["uncaptured_publications"].append({
                "role": EDITION_ROLES[kind], "type": kind, "url": url or pub.findtext("urlPubOficial"),
            })

    for url, role, entry in _camara_fixtures().get(urn, []):
        if (cache / _filename(url)).is_file():
            add(url, role, {"collection": "pilot", "file": _filename(url)}, expected_digest=entry["sha256"])
        else:
            add(url, role, {"collection": "fixture", "file": entry["path"]}, entry["fetched_at"])
    if url := CAMARA_ORIGINAL.get(uid):
        entry = json.loads((ROOT / "overlay/native/originals/catalogue.json").read_bytes())[urn]
        if entry["source_url"] != url:
            raise ValueError(f"Unlinked Câmara original for {urn}")
        add(url, "original", {"collection": "f2", "file": _filename(url)}, expected_digest=entry["sha256"])

    if primary_url not in editions:
        raise ValueError(f"Baseline publication missing or unlinked for {urn}: {primary_url}")
    return editions[primary_url], list(editions.values()), evidence
