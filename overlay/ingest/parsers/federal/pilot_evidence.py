"""Verify archived annex receipts and publisher annotations without contacting a publisher."""
import base64
from collections import Counter, defaultdict, deque
from datetime import date, datetime, timedelta
from functools import cache
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

from .annexes import References, SEAL_DIGESTS
from .verify_publication_sample import visible_characters


# The receipt set binds each attachment to a specific act *and edition*. Checking
# only self-reported hashes in a replaceable receipt would permit substitution.
ANNEX_RECEIPTS_SHA256 = "6edb641d00ca9a6d73a6b4ad459e274d5070b9f12d4f02d9acb6e788f7783f49"
REVIEWED = Path(__file__).with_name("reviewed")
MONTHS = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _exact(archive, ref):
    sha = ref["sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", sha) or ref["capture_path"] != f"blobs/{sha[:2]}/{sha}":
        raise ValueError("Invalid federal evidence path")
    data = (archive / ref["capture_path"]).read_bytes()
    if digest(data) != sha or len(data) != ref["bytes"]:
        raise ValueError(f"Federal evidence bytes disagree: {sha}")
    return data


def load_annex_evidence(archive):
    reports = archive / "ocr-media-rebuild" / "reports"
    raw = (reports / "federal-annexes.jsonl").read_bytes()
    if digest(raw) != ANNEX_RECEIPTS_SHA256:
        raise ValueError("Archived federal annex receipt set changed")
    rows = [json.loads(line) for line in raw.splitlines()]
    receipts = {row["id"]: row for row in rows}
    if len(receipts) != len(rows):
        raise ValueError("Duplicate federal annex ID")
    for sha in {s["publication_sha256"] for r in rows for s in r.get("collection_sections", [])}:
        if not re.fullmatch(r"[0-9a-f]{64}", sha) or digest((archive/"blobs"/sha[:2]/sha).read_bytes()) != sha:
            raise ValueError("Federal bound volume digest mismatch")
    return receipts


@cache
def _registry():
    return json.loads((REVIEWED / "gazettes.json").read_text())


def _presidency_evidence(receipt, archive):
    pdfs, images, transcripts = set(), set(), set()
    for group in ("presidency", "alternate_sources"):
        info = receipt.get(group)
        if info is None:
            continue
        if info["id"] != receipt["id"]:
            raise ValueError("Foreign alternate source")
        for part in info["sources"] + info["assets"]:
            raw = _exact(archive, part)
            if group == "alternate_sources":
                if part.get("machine_transcription"):
                    _exact(archive, part["machine_transcription"])
                continue
            sha1 = base64.b32encode(hashlib.sha1(raw).digest()).decode()
            mime = part["media_type"]
            listing = [part["timestamp"], part["source_url"], mime, sha1]
            if sha1 != part["archive_sha1_base32"] or listing not in json.loads(_exact(archive, part["catalogue"])):
                raise ValueError("Presidency source differs from CDX catalogue")
            if mime == "application/pdf":
                if not raw.startswith(b"%PDF-"):
                    raise ValueError("Invalid archived PDF signature")
                pdfs.add(part["sha256"])
            if mime.startswith("image/"):
                signatures = {"image/gif": (b"GIF87a", b"GIF89a"), "image/jpeg": (b"\xff\xd8\xff",),
                              "image/png": (b"\x89PNG\r\n\x1a\n",)}
                if not raw.startswith(signatures.get(mime, ())):
                    raise ValueError("Invalid archived image signature")
                images.add(part["sha256"])
            ocr = part.get("unreviewed_ocr", {})
            if ocr and (ocr["source_sha256"] != part["sha256"] or ocr["source_url"] != part["source_url"]):
                raise ValueError("Presidency OCR parent differs")
            if ocr.get("transcription"):
                transcript = _exact(archive, ocr["transcription"]).decode()
                if mime == "application/pdf" and not transcript.startswith("[Página 1]"):
                    raise ValueError("Invalid Presidency OCR")
                # The image OCR pass records zero-byte attempts as well as successes.
                if transcript.strip():
                    transcripts.add(part["sha256"])
    return sorted(pdfs), sorted(images), sorted(transcripts)


def _legal_body(html):
    roots = list(re.finditer(r"<html\b", html, re.I))
    if len(roots) == 2:
        return re.split(r"</html\s*>", html[roots[1].start():], maxsplit=1, flags=re.I)[0]
    return html


def _attachment_matches(url, html, assets):
    # The parser emits one guard per non-seal reference in source order. Match
    # individual reviewed URLs or inline hashes, including repeated tag types.
    by_role = defaultdict(deque)
    parser = References()
    parser.feed(_legal_body(html))
    parser.close()
    reviewed = {(a["role"], a["source_url"], a["sha256"]) for a in assets if a.get("transcriptions")}
    for index, (role, ref) in enumerate(parser.assets, 1):
        if ref.startswith("data:"):
            try:
                header, payload = ref.split(",", 1)
                if not header.lower().endswith(";base64"):
                    raise ValueError("not base64")
                sha = digest(base64.b64decode(re.sub(r"\s", "", payload), validate=True))
            except ValueError:
                sha = None
            if sha in SEAL_DIGESTS:
                continue
            match = (role, f"{url}#embedded-{index}", sha) in reviewed
        else:
            link = urljoin(url, ref)
            parts = urlsplit(link)
            if parts.scheme == "http" and parts.hostname in {"www2.camara.leg.br", "legis.senado.leg.br"}:
                link = parts._replace(scheme="https").geturl()
            match = any(r == role and source == link for r, source, _ in reviewed)
        by_role[role].append(match)
    return by_role


def _reviewed_annex_numbers(publications, receipt, passages):
    """Numbered gazette regions must also print that heading in the reviewed text."""
    verified = set()
    for publication in publications:
        labels = {region["label"] for region in publication["regions"]}
        for part in receipt["assets"]:
            label = part.get("label", "")
            if (part.get("role") != "gazette_annex" or part.get("sha256") != publication["sha256"]
                    or part["source_url"] != publication["source_url"] or label not in labels):
                continue
            number = re.match(r"Anexo\s+([IVXLCDM]+)\b", label, re.I)
            if number:
                roman = number[1].upper()
                heading = re.compile(rf"^[ \t]*ANEXO[ \t]+{roman}\b", re.I | re.M)
                if any(heading.search(passages[t["sha256"]]["text"]) for t in part.get("transcriptions", [])):
                    verified.add(roman)
    return verified


_OWN_ANNEX = re.compile(
    r"(?:(?:conforme indicado no|segundo especificado no|de acordo com a distribuição do|"
    r"programas de trabalho constantes do)\s+anexo\s+([IVXLCDM]+)|"
    r"anexo\s+([IVXLCDM]+)\s+(?:a este|deste)\s+decreto)", re.I
)


def apply_annex_evidence(doc, receipt, archive, html=None):
    """Enrich a fresh primary edition with reviewed passages. Fail on broken custody."""
    if receipt["id"] != doc["id"] or receipt["publication_sha256"] != doc["capture"]["sha256"]:
        raise ValueError("Annex receipt belongs to a different act or publication")
    if receipt["status"] != ("unresolved" if receipt["gaps"] else "complete"):
        raise ValueError("Annex status and gaps disagree")
    pdfs, images, ocr = _presidency_evidence(receipt, archive)
    if receipt.get("gazette_catalogue"):
        _exact(archive, receipt["gazette_catalogue"])
    for section in receipt.get("collection_sections", []):
        if section["id"] != doc["id"]:
            raise ValueError("Foreign collection section")
        _exact(archive, section["section_transcription"])

    passages, assets = {}, set()
    for part in receipt["assets"]:
        if not part.get("sha256") and receipt["gaps"]:
            continue
        _exact(archive, part)
        if part.get("machine_transcription"):
            _exact(archive, part["machine_transcription"])
        if not part.get("transcriptions") and not receipt["gaps"]:
            raise ValueError("Complete receipt has unreviewed attachment")
        for transcript in part.get("transcriptions", []):
            body = _exact(archive, transcript).decode().strip()
            if not body:
                raise ValueError("Empty reviewed passage")
            sha = transcript["sha256"]
            assets.add(part["sha256"])
            if sha not in passages:
                article = {"number": f"anexo-fonte-{len(passages) + 1}", "text": body,
                           "history": "unavailable", "source_url": part["source_url"],
                           "source_sha256": part["sha256"], "transcription_sha256": sha}
                for key in ("page", "box_points", "image_region", "image_regions", "page_spans"):
                    if key in part:
                        article[f"source_{key}"] = part[key]
                passages[sha] = article


    # Clear only individually explained gaps. A new parser rule must survive an
    # older 'complete' receipt, even for a record with other reviewed material.
    resolved = []
    numbered = set()
    entry = _registry().get(doc["id"])
    if entry and entry["parent_sha256"] == receipt["publication_sha256"]:
        publications = [entry, *entry.get("additional_publications", [])]
        numbered = _reviewed_annex_numbers(publications, receipt, passages)
        if all(p["sha256"] in assets for p in publications):
            resolved.extend(entry.get("resolved_labels", []))
            resolved.extend({"reason": "referenced_annex_absent_after_signature", "label": r["label"]}
                            for r in entry["regions"] if "box" in r)
    references = defaultdict(deque)
    if html and any(g["reason"] == "unverified_attachment" for g in doc.get("publication_gaps", [])):
        references = _attachment_matches(doc["source_url"], html, receipt["assets"])
    gaps = list(receipt["gaps"])
    for gap in doc.get("publication_gaps", []):
        if gap["reason"] == "unverified_attachment" and references[gap["role"]]:
            if references[gap["role"]].popleft():
                continue
        if gap["reason"] == "referenced_annex_absent_after_signature":
            ref = _OWN_ANNEX.fullmatch(gap.get("label", ""))
            if ref and (ref[1] or ref[2]).upper() in numbered:
                continue
        if gap not in resolved and gap not in gaps:
            gaps.append(gap)
    if not doc["articles"] and not gaps:
        gaps.append({"reason": "no_official_articles"})
    for article in passages.values():
        doc["articles"].append(article)
        doc["text"] += "\n\n" + article["text"]
    if gaps:
        doc["publication_gaps"] = gaps
    else:
        doc.pop("publication_gaps", None)
    doc["availability"] = "metadata_only" if gaps else "full_text"
    return {"annex_status": receipt["status"], "receipt_sha256": digest(json.dumps(
                receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()),
            "reviewed_passages": len(passages), "reviewed_asset_sha256": sorted(assets),
            "presidency_pdf_sha256": pdfs, "presidency_image_sha256": images,
            "unreviewed_ocr_source_sha256": ocr, "gap_reasons": sorted({g["reason"] for g in gaps})}


def _matches_xml(node, value):
    """Compare the parser's nested annotation to source nodes, including repeated leaves."""
    if not len(node):
        return value == (node.text or "")
    if not isinstance(value, dict) or value.keys() != {n.tag for n in node}:
        return False
    for tag, field in value.items():
        nodes = node.findall(tag)
        values = field if isinstance(field, list) else [field]
        if len(nodes) != len(values) or not all(_matches_xml(n, v) for n, v in zip(nodes, values)):
            return False
    return True


def _xml_status(vides, observed):
    labels = {"Declaração de Revogação Permanente da Norma no Todo": "revoked",
              "Declaração de Revigoração Permanente da Norma no Todo": "in_force"}
    decisions = []
    for index, link in enumerate(vides):
        label = link.findtext("comentario", "")
        if "norma no todo" not in label.casefold():
            continue
        status = labels.get(label, "unknown")
        if (not link.findtext("codnormaposterior", "").isdecimal() or not link.findtext("edicao", "").isdecimal()
                or list(link.findall("./itens/*")) or link.findtext("itens")):
            status = "unknown"
        raw = link.findtext("datapub")
        try:
            day = datetime.strptime(raw or "", "%d/%m/%Y").date().isoformat()
            if day > observed:
                status = "unknown"
        except ValueError:
            day = None
            if raw:
                status = "unknown"
        decisions.append((day, index, status))
    if not decisions:
        return "unknown", []
    if len(decisions) > 1 and any(d[0] is None for d in decisions):
        return "unknown", [d[1] for d in decisions]
    if len(decisions) > 1:
        latest = max(d[0] for d in decisions)
        decisions = [d for d in decisions if d[0] == latest]
    statuses = {d[2] for d in decisions}
    return statuses.pop() if len(statuses) == 1 else "unknown", [d[1] for d in decisions]


def _verify_deferred_versions(doc, visible):
    # Independently read dated publisher clauses (including the cited amending
    # law) and require both boundaries of each asserted deferred interval.
    clauses = {}
    for match in re.finditer(r"dia(\d{1,2})[ºo°]?de([a-zç]+)de(\d{4}),quantoaos?arts?\."
                             r"([\d,e-]+);\(([^()]+)\)", visible):
        if match[2] not in MONTHS:
            continue
        effective = date(int(match[3]), MONTHS.index(match[2]) + 1, int(match[1]))
        citation = re.search(r"(?:lei(?:complementar)?|medidaprovisória)n[ºo°]?[\d.]+,de"
                             r"(\d{1,2}/\d{1,2}/\d{4})", match[5])
        if not citation:
            continue
        amendment_date = datetime.strptime(citation[1], "%d/%m/%Y").date()
        if (effective - amendment_date).days <= 30:
            continue
        for target in re.split("[,e]", match[4]):
            clauses[target] = effective, citation[0]
    verified = []
    for a in doc["articles"]:
        if a.get("history") != "verified" and not a.get("versions"):
            if a["number"] in clauses:
                raise ValueError("Missing article version for explicit deferred commencement")
            continue
        pair = a.get("versions", [])
        claim = clauses.get(a["number"])
        if a.get("history") != "verified" or len(pair) != 2 or not claim:
            raise ValueError("Unsupported article version history")
        effective, citation = claim
        first, current = pair
        prior = (effective - timedelta(days=1)).isoformat()
        if (first.get("status") != "not_yet_in_force" or current.get("status") != "in_force"
                or first.get("effective_from") != doc["date"] or first.get("effective_to") != prior
                or current.get("effective_from") != effective.isoformat() or current["effective_to"] is not None):
            raise ValueError("Article version intervals differ from commencement clause")
        for v in pair:
            amendment = re.sub(r"\s+", "", v.get("amended_by") or "").casefold()
            if (amendment != citation or v.get("evidence") != "commencement_clause"
                    or v.get("text") != a["text"]):
                raise ValueError("Article version citation or passage differs")
        verified.append(a["number"])
    return verified


# Recognizable phrases are a reproducible check on publisher notes, not a
# census of all parenthetical language (which often consists of operative text).
_MARKERS = re.compile(r"(?:redaçãodad[ao]|acrescid[oa]|incluíd[oa]|revogad[oa])pel[ao]")


def _expected_commencement(doc, publications, visible):
    publication = next((p.findtext("data") for p in publications if p.findtext("tipo") == "PUB"), None)
    if not publication:
        return None
    clauses = []
    for article in doc["articles"]:
        if re.search(r"\b(?:anexo|apêndice|regulamento)\b", article.get("title_path", ""), re.I):
            continue
        text = re.sub(r"\s+", "", article["text"]).casefold()
        if re.search(r"entra(?:rá)?emvigor", text):
            clauses.append(text)
    if len(clauses) != 1 or clauses[0] not in visible:
        return None
    match = re.fullmatch(r"art\.\d+[º°o]?[.\-]?(estalei|estecódigo|estedecreto)entra(?:rá)?emvigor"
                         r"(?:nadatadesuapublicação|(?:dentrode|após)(\d{1,3}|centoeoitenta)"
                         r"diasacontardesuapublicação)\.", clauses[0])
    if not match:
        return None
    types = {"estedecreto": {"decreto"}, "estecódigo": {"lei", "lei.complementar"},
             "estalei": {"lei", "lei.complementar"}}
    if doc.get("doc_type") not in types[match[1]]:
        return None
    base = datetime.strptime(publication, "%d/%m/%Y").date()
    days = 180 if match[2] == "centoeoitenta" else int(match[2] or 0)
    return (base + timedelta(days=days)).isoformat()


def verify_annotations(doc, html, xml=None, *, primary=True):
    """Check primary HTML and XML independently of the parser's extraction helpers."""
    visible = visible_characters(_legal_body(html)).casefold()
    parsed = re.sub(r"\s+", "", doc["text"]).casefold()
    source_markers = Counter(_MARKERS.findall(visible))
    actual_markers = Counter(_MARKERS.findall(parsed))
    first = doc["articles"][0]["text"].splitlines()[0] if doc["articles"] else ""
    start = visible.find(re.sub(r"\s+", "", first).casefold()) if first else 0
    preamble = visible[:max(0, start)]
    # Include the actual omitted parenthetical text in the ledger. Preambles
    # can carry amendments to the ementa before the first operative article.
    omitted_notes = sorted({m[0] for m in re.finditer(r"\([^()]{0,600}\)", visible)
                            if _MARKERS.search(m[0]) and m[0] not in parsed})
    versions = _verify_deferred_versions(doc, visible)
    evidence = doc.get("status_evidence")
    pubs, vides = [], []
    if xml is not None:
        if primary and evidence is None:
            raise ValueError("Missing annotation XML evidence")
        node = ElementTree.fromstring(xml)
        pubs = node.findall(".//documento/publicacoes/publicacao")
        vides = node.findall(".//documento/vides/vide")
    if evidence is not None:
        if xml is None or digest(xml) != evidence["sha256"]:
            raise ValueError("Unverified annotation XML")
        for nodes, rows in [(vides, doc["act_history"]), (pubs, evidence["publications"])]:
            if len(nodes) != len(rows) or not all(_matches_xml(n, r) for n, r in zip(nodes, rows)):
                raise ValueError("Publisher XML annotation differs")
        status, indexes = _xml_status(vides, doc["fetched_at"][:10])
        if (status, indexes) != (doc["status"], evidence["vide_indexes"]):
            raise ValueError("Decisive publisher status annotations differ")
    elif doc.get("status", "unknown") != "unknown" or doc.get("act_history"):
        raise ValueError("Status or history without publisher evidence")
    commencement = doc.get("commencement_date")
    if commencement != _expected_commencement(doc, pubs, visible):
        raise ValueError("Commencement date differs from the publication and act-wide clause")
    return {"xml_vides": len(vides), "xml_publications": len(pubs),
            "xml_status_checked": evidence is not None,
            "verified_status": doc.get("status", "unknown") if evidence else None,
            "commencement_date": commencement, "versioned_articles": versions,
            "visible_annotation_markers": sum(source_markers.values()),
            "preamble_annotation_markers": len(_MARKERS.findall(preamble)),
            "omitted_parenthetical_notes_normalized": omitted_notes,
            "retained_annotation_markers": sum((source_markers & actual_markers).values())}
