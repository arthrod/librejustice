"""Verify acquired ALESP sources and materialize an inventory-preserving JSONL."""
import argparse
from codecs import charmap_decode
from collections import Counter
from encodings.cp1252 import decoding_table
import gzip
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import subprocess
import unicodedata
from urllib.parse import urlsplit

from .acquire import database_path, linked_ficha
from overlay.ingest.core.runner import IncompleteInventoryError
from .alesp import parse_act_html, safe_record
from .strike import StrikeMarkup
from . import result_cache
from .assembly_titles import unique_registrations, registered_caption


HTML_REVISION = 2


def fold(text):
    return " ".join(unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().split())


MONTHS = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()


def title_match(body, kind, number, iso_date):
    year, month, day = map(int, iso_date.split("-"))
    kind = r"[ .-]+".join(re.escape(t) for t in fold(kind).split("."))
    heading = re.compile(r"^" + kind + r"\s+(?:n(?:o|umero)?\s*)?(\d+(?:-[a-z]+)?)\s*,?\s+"
                         r"(?:de\s+)?(\d{1,2})(?:o)?\s+(?:de\s+)?([a-z]+)\s+(?:de\s+)?(\d{4})[.;]?$")
    lines = [fold(line).replace(".", "") for line in body.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        for candidate in (line, " ".join(lines[i:i + 2])):
            match = heading.fullmatch(candidate)
            if match:
                # A law that subsequently cites or reproduces another law stays
                # identified by its own first signed heading.
                if (match[1], int(match[2]), match[3], int(match[4])) != (
                    str(number).lower(), day, MONTHS[month - 1], year
                ):
                    return None
                return candidate
    return None


def subject_key(value):
    return " ".join(re.findall(r"[a-z0-9]+", fold(value)))


def unique_unnumbered_subjects(db):
    """Distinguish instruments issued on the same date using official catalogue subjects."""
    from collections import defaultdict
    groups = defaultdict(list)
    for act_id, raw in db.execute("SELECT id,listing FROM acts WHERE CAST(json_extract(listing,'$.nuNorma') AS TEXT)='0'"):
        row = json.loads(raw)
        subject = subject_key(row.get("dsEmenta") or "")
        if len(subject.split()) >= 8:
            groups[(row.get("tipo"), row.get("data"), subject)].append(act_id)
    return {ids[0]: subject for (_, _, subject), ids in groups.items() if len(ids) == 1}


def unnumbered_identity(doc, heading, body, subject):
    if not subject or doc["number"] != "0" or subject_key(doc["text"]) != subject:
        return False
    year, month, day = map(int, doc["date"].split("-"))
    kind = fold(doc["doc_type"]).replace(".", " ")
    caption = f"{kind} de {day} de {MONTHS[month - 1]} de {year}"
    printed = re.sub(r"\b1\.?o\b", "1", fold(heading))
    return subject_key(printed) == caption and (subject_key(body) + " ").startswith(subject + " ")


def contradictory_heading(title, doc):
    title = fold(title).replace(".", "")
    kind = r"[ .-]+".join(re.escape(t) for t in fold(doc["doc_type"]).split("."))
    label = re.match(r"^" + kind + r"\s+(?:n(?:o|umero)?\s*)?(\d+)\b", title)
    if label and doc["number"].isdigit() and int(label[1]) != int(doc["number"]):
        return True
    signed = re.search(r"\b(\d{1,2})\s+de\s+([a-z]+)\s+de\s+(\d{4})\b", title)
    if signed and signed[2] in MONTHS:
        date = f"{int(signed[3]):04}-{MONTHS.index(signed[2]) + 1:02}-{int(signed[1]):02}"
        return date != doc["date"]
    return False


# Browser Windows-1252 maps its five unassigned bytes to the corresponding
# C1 controls. Preserve these source characters as well as curly quotes.
BROWSER_CP1252 = "".join(chr(i) if ch == "\ufffe" else ch for i, ch in enumerate(decoding_table))


def decode_html(raw):
    enc = re.search(rb'charset\s*=\s*["\x27]?([\w-]+)', raw[:2000], re.I)
    try:
        return raw.decode(enc[1].decode() if enc else "utf-8")
    except (LookupError, UnicodeDecodeError):
        return charmap_decode(raw, "strict", BROWSER_CP1252)[0]


class ActBody(HTMLParser):
    """Read the official act from its heading, excluding page chrome and metadata."""
    def __init__(self):
        super().__init__()
        self.strikes = StrikeMarkup()
        self.inside_body = False
        self.first_visible = True
        self.caption_fragments = []
        self.prose = []
        self.unlinked_text = []
        self.in_prose = False
        self.preformatted = False
        self.anchor = None
        self.ambiguous = False
        self.heading = []
        self.body = []
        self.in_heading = False
        self.heading_tag = None
        self.heading_ended_at_break = False
        self.started = False
        self.complete = False
        self.skip = None
        self.attachments = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        self.strikes.start(tag, attr)
        if self.strikes.struck:
            return
        if tag == "pre":
            self.preformatted = True
        if tag == "body":
            self.inside_body = True
        if not self.started and (tag == "h1" or (tag == "p" and {"titulo", "tituloato", "atos"}.intersection(attr.get("class", "").lower().split()))):
            self.heading_tag = tag
            self.in_heading = self.started = True
        if tag == "br" and self.in_heading and self.heading_tag == "p":
            caption = fold("".join(self.heading))
            if re.fullmatch(r"(?:decreto(?:-lei)?|lei|resolucao|ato|decisao)\b.{2,105}\b\d{4}[.;]?", caption):
                self.in_heading = False
                self.heading_ended_at_break = True
        if tag in {"script", "style"}:
            self.skip = tag
        if self.started:
            if tag in {"p", "pre", "article", "blockquote", "li", "td"}:
                self.in_prose = True
                self.prose.append(" ")
            path = (attr.get("src") or attr.get("data") or attr.get("href") or "").strip()
            if path and tag in {"img", "object", "embed", "iframe"}:
                self.attachments.append(path)
            if tag == "a" and path and not path.startswith("#"):
                self.anchor = (path, [], len(self.attachments))
            if tag in {"p", "br", "div", "tr", "td", "h1", "h2", "h3", "li"}:
                self.body.append("\n")
                self.unlinked_text.append("\n")

    def handle_endtag(self, tag):
        deleted = self.strikes.struck
        self.strikes.end(tag)
        if deleted:
            return
        if tag == "pre":
            self.preformatted = False
        if tag == "p" and self.caption_fragments and not self.started:
            self.caption_fragments.clear()
            self.first_visible = False
        if tag == "a" and self.anchor:
            path, label, pos = self.anchor
            self.anchor = None
            caption = fold("".join(label))
            file_link = re.search(r"\.(pdf|jpe?g|png|gif|webp|tiff?|docx?|xlsx?|xlsm|csv|ods|odt|rtf|zip)(?:$|[?#])", path, re.I)
            appendix = re.search(r"\b(anexo|anexos|apendice|tabela|quadro|mapa|integra|arquivo|figura|imagem)\b", caption)
            # A named federal Senate resolution is cited authority, including
            # when its official publication happens to be a PDF.
            senate_citation = (urlsplit(path).hostname in {"www.senado.leg.br", "legis.senado.leg.br"}
                               and re.fullmatch(r"resolucao do senado federal n[o.° ]*\d+[,. ]+de [\d/]+", caption))
            if (file_link or appendix) and not senate_citation:
                self.attachments.insert(pos, path)
                if not appendix and not re.search(r"(?:anexo|apendice|tabela|quadro|mapa)", path, re.I):
                    self.ambiguous = True
        if tag in {"p", "pre", "article", "blockquote", "li", "td"}:
            self.in_prose = False
        if tag == self.skip:
            self.skip = None
        if tag == self.heading_tag:
            self.in_heading = False
        if tag in {"body", "html"}:
            self.complete = True

    def handle_data(self, data):
        if self.skip == "style":
            self.strikes.stylesheet(data)
        if self.strikes.struck:
            return
        if not self.preformatted:
            data = re.sub(r"[ \t\r\n\f]+", " ", data)
        if self.inside_body and not self.started and not self.skip and data.strip():
            if self.first_visible:
                caption = " ".join([*self.caption_fragments, data.strip()])
                folded = fold(caption)
                if re.fullmatch(r"(?:decreto(?:-lei)?|lei|resolucao|ato|decisao)\b.{2,105}\b\d{4}[.;]?", folded):
                    self.started = True
                    self.heading.append(caption)
                    return
                if len(self.caption_fragments) < 3 and re.fullmatch(
                    r"(?:decreto(?:[- ]lei| legislativo)?|lei(?: complementar)?|resolucao)\s*"
                    r"(?:n[.o° ]*(?:\d[.\d-]*,?(?:\s+de\s+\d{1,2}\s+de\s+[a-z]+)?)?)?", folded
                ):
                    self.caption_fragments.append(data.strip())
                    return
            self.first_visible = False
        if self.started and not self.skip:
            if self.anchor:
                self.anchor[1].append(data)
            if self.in_prose and not self.anchor:
                self.prose.append(data)
            if self.in_heading:
                self.heading.append(data)
            else:
                self.body.append(data)
                if not self.anchor:
                    self.unlinked_text.append(data)


def normalize(base, raw, url, digest, fetched, *, attachment_text=None, catalog_number=None, catalog_subject=None, registered=False, defer_pdf_ocr=None):
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("source_digest_mismatch")
    method = "html"
    if raw.startswith(b"%PDF-"):
        from .transcribe import extract
        if defer_pdf_ocr is None:
            defer_pdf_ocr = os.getenv("JL_ALESP_DEFER_PDF_OCR") == "1"
        text, method = extract(raw, defer_pdf_ocr=True) if defer_pdf_ocr else extract(raw)
        heading = title_match(text[:80_000], base["doc_type"], base["number"], base["date"])
        if not heading:
            raise ValueError("pdf_identity_unverified")
        if attachment_text:
            text += "\n\n" + attachment_text
        title = base.get("title") or heading
        articles = []
        consolidated = False
        media = "application/pdf"
    else:
        html = decode_html(raw)
        body = ActBody()
        body.feed(html)
        ficha = linked_ficha(raw)
        printed = " ".join(" ".join(body.heading).split())
        signed_identity = title_match(printed, base["doc_type"], catalog_number or base["number"], base["date"])
        if not signed_identity and registered:
            signed_identity = registered_caption(base, printed, "".join(body.unlinked_text), url)
        if not signed_identity and catalog_subject:
            signed_identity = unnumbered_identity(base, printed, "".join(body.body), catalog_subject)
        if (not body.complete or not body.heading or
                (ficha != base["id_norma"] if ficha else not signed_identity)):
            raise ValueError("html_identity_or_completeness_unverified")
        if contradictory_heading(" ".join(body.heading), base):
            raise ValueError("html_heading_conflicts_with_inventory")
        if body.ambiguous:
            raise ValueError("linked_document_scope_unverified")
        if body.attachments and attachment_text is None:
            raise ValueError("linked_content_requires_extraction")
        title = " ".join("".join(body.heading).split())
        text = "\n".join(" ".join(line.split()) for line in "".join(body.body).splitlines() if line.strip())
        if attachment_text:
            text += "\n" + attachment_text
        options = dict(publication_date_override=base.get("publication_date"), source_url=url, discover_siblings=False, urn_override=base["id"],
                       date_override=base["date"], doc_type_override=base["doc_type"], number_override=base["number"])
        parsed = parse_act_html(html, {}, paragraph_breaks=body.heading_ended_at_break, **options)
        lines = "".join(body.unlinked_text)
        printed_article = any(re.match(r"^art(?:igo|\.)\s*\d+[.o\s]*[-:]", fold(line.replace("–", "-").replace("—", "-")))
                              for line in lines.splitlines())
        if not parsed["articles"] and printed_article:
            parsed = parse_act_html(html, {}, paragraph_breaks=True, **options)
        articles = parsed["articles"]
        if not articles:
            prose = fold(" ".join(body.prose) + " " + (attachment_text or "")).replace(fold(base["text"]), "")
            operative = re.search(r"\b(?:art(?:igo)?\.?\s*\d|decid[eiu]|design[oa]|resolv[eo]|nomei[ao]|"
                                  r"estabelec[eio]|institu[io]|autoriz[ao]|determin[ao]|promulg[ao]|decret[ao]|"
                                  r"orden[ao]|conced[eo]|aprov[ao]|revog[ao]|convoc[ao]|declar[ao]|faz saber|"
                                  r"faco saber|fica[m]?|cessand[oa]|atribuind[oa])", prose)
            issuer_text = fold(lines).replace(fold(base["text"]), "")
            assembly_action = re.search(r"\b(?:mesa|presidente) da assembleia legislativa do estado de sao paulo\b"
                                        r".{0,2500}?\b(?:decide|resolve|constitui|designa|nomeia)\b", issuer_text)
            if not (operative or printed_article or assembly_action):
                raise ValueError("nonarticle_body_unverified")
        consolidated = parsed["consolidated"]
        media = "text/html"
    residue = fold(text).replace(fold(base["text"]), "").strip()
    if len(residue.split()) < 8:
        raise ValueError("no_independent_act_body")
    result = {**base, "extraction_method": method, "source_url": url, "fetched_at": fetched, "title": title, "text": text,
            "articles": articles, "availability": "full_text", "consolidated": consolidated,
            "capture": {"sha256": digest, "media_type": media, "retrieved_at": fetched,
                        "role": "consolidated_text" if consolidated else "original_text"}}
    if (base.get("capture") or {}).get("role") == "inventory" and "source_situation" in base:
        result["status_evidence"] = {"source_url": base["source_url"], "capture": base["capture"],
                                     "title": base["title"]}
    for field in ("commencement_date", "retroactive_effects_from"):
        result.pop(field, None)
        if media == "text/html" and field in parsed:
            result[field] = parsed[field]
    if media == "text/html":
        if parsed["status"] == "revoked":
            result["status"] = "revoked"
        result["alesp_markup_revision"] = HTML_REVISION
    return result


def recover(db, root, doc, **options):
    doc = safe_record(doc)
    result, state = recover_capture(db, root, doc, **options)
    if state == "unclosed deletion obscures remaining ALESP text" and doc.get("availability") == "full_text":
        pending = result.get("official_body_capture") or {}
        previous = doc.get("capture") or {}
        if (previous.get("role") in {"original_text", "consolidated_text"}
                and re.fullmatch(r"[a-f0-9]{64}", previous.get("sha256", ""))
                and pending.get("sha256") and pending["sha256"] != previous["sha256"]):
            return {**doc, "pending_capture_review": {**pending, "reason": state}}, "previously_verified"
    if state != "verified" or doc.get("availability") != "full_text":
        return result, state
    prior = {str(a["number"]): a for a in doc.get("articles", [])
             if isinstance(a, dict) and a.get("history") == "verified" and a.get("versions")}
    if not prior:
        return result, state
    enriched_articles = []
    for article in result["articles"]:
        old = prior.get(str(article["number"]))
        if old:
            same_text = " ".join(article["text"].split()) == " ".join(old["text"].split())
            versions = [v for v in old["versions"] if v.get("effective_to") or
                        (same_text and article.get("status") != "revoked")]
            if versions:
                article = {**article, "history": "verified", "versions": versions}
        enriched_articles.append(article)
    return {**result, "articles": enriched_articles}, state


def recover_capture(db, root, doc, *, has_assets, has_gazette=False, unique_subjects=None, registrations=None):
    row = db.execute("SELECT state,url,sha,fetched,listing FROM acts WHERE id=?",
                     (doc["id_norma"],)).fetchone()
    if doc.get("availability") == "full_text":
        capture = doc.get("capture") or {}
        articles = doc.get("articles") or []
        evidence = (re.fullmatch(r"[0-9a-f]{64}", str(capture.get("sha256", "")))
                    and capture.get("role") in ("original_text", "consolidated_text")
                    and doc.get("source_url") and doc.get("text", "").strip()
                    and any(isinstance(a, dict) and a.get("text", "").strip() for a in articles))
        unchanged = row and row[0] == "captured" and row[2] == capture.get("sha256")
        replay_markup = capture.get("media_type") == "text/html" and doc.get("alesp_markup_revision") != HTML_REVISION
        if evidence and (not row or row[0] != "captured" or (unchanged and not replay_markup)):
            return doc, "previously_verified"
        # Rebuild from the official catalogue summary before parsing updated bytes.
        listing = json.loads(row[4] or "{}") if row else {}
        doc = {key: value for key, value in doc.items() if key not in ("capture", "article_versions")}
        doc.update(availability="metadata_only", text=listing.get("txtEmenta") or "", articles=[])
    if has_gazette:
        edition = db.execute("SELECT url,sha,fetched,excerpt,status,viewer_url FROM gazette_records WHERE id=?",
                             (doc["id_norma"],)).fetchone()
        if edition and not edition[1] and edition[4] != "gazette_page_candidates" and (not row or row[0] != "captured"):
            status = edition[4]
            if status == "archival_register_only":
                from .gazette import catalog_reference
                ref = catalog_reference(root, doc["id_norma"])
                if ref:
                    return {**doc, "archival_reference": ref}, status
            if edition[5]:
                return {**doc, "gazette_viewer_url": edition[5]}, status
        if edition and edition[4] == "gazette_page_candidates" and (not row or row[0] != "captured"):
            from .gazette_pages import candidate_files
            return {**doc, "gazette_page_candidates": candidate_files(db, doc["id_norma"])}, edition[4]
        if edition and edition[1] and (not row or row[0] != "captured" or row[2] == edition[1]):
            url, sha, stamp, excerpt, status, viewer = edition
            proof = {"url": url, "sha256": sha, "retrieved_at": stamp, "media_type": "application/pdf",
                     "file": f"blobs/{sha[:2]}/{sha}.gz", "viewer_url": viewer}
            if not excerpt:
                return {**doc, "gazette_page_capture": proof}, status
            with gzip.open(root / proof["file"]) as pdf:
                if hashlib.sha256(pdf.read()).hexdigest() != sha:
                    return doc, "gazette_digest_mismatch"
            from .reviewed_regions import metadata
            region = metadata(doc["id_norma"], sha)
            if region:
                proof.update(page=region["page"], rectangle_points=region["rectangle_points"],
                             text_sha256=region["text_sha256"], source_note=region.get("source_note"))
            return {**doc, "gazette_page_capture": proof, "source_url": url, "text": excerpt,
                    "availability": "full_text", "articles": [], "consolidated": False, "fetched_at": stamp,
                    "extraction_method": "reviewed_gazette_region" if region else "bounded_gazette_segment", "capture": {
                        "sha256": sha, "media_type": "application/pdf", "role": "original_text",
                        "retrieved_at": stamp}}, "verified"
    if not row or row[0] != "captured":
        return doc, row[0] if row else "absent_from_listing"
    _, url, digest, stamp, listing = row
    catalog = json.loads(listing or "{}")
    catalog_number = None
    catalog_subject = (unique_subjects or {}).get(doc["id_norma"]) if catalog.get("urlIntegraListaPesquisa") == url else None
    registered = (doc["id_norma"] in (registrations or ()) and catalog.get("urlIntegraListaPesquisa") == url)
    suffix = str(catalog.get("dsComplementoNorma") or "").strip()
    if (base_number := doc["number"]) != "0" and re.fullmatch("[A-Za-z]+", suffix):
        if catalog.get("urlIntegraListaPesquisa") == url and str(catalog.get("nuNorma")) == base_number:
            catalog_number = base_number + "-" + suffix
    with gzip.open(root / "blobs" / digest[:2] / (digest + ".gz")) as blob:
        raw = blob.read()
    supplement, sources = None, []
    if has_assets:
        from .assets import attachments
        supplement, sources = attachments(db, doc["id_norma"])
    if hashlib.sha256(raw).hexdigest() != digest:
        return doc, "source_digest_mismatch"
    expected_volumes = None
    if raw.startswith(b"%PDF-") and db.execute("SELECT 1 FROM sqlite_master WHERE name='finance_parts'").fetchone():
        volumes = db.execute("SELECT urls,listing FROM finance_parts WHERE id=? AND sha=?", (doc["id_norma"], digest)).fetchone()
        if volumes:
            expected_volumes = json.loads(volumes[0])
            doc = {**doc, "attachment_listing_capture": json.loads(volumes[1])}
    if sources:
        from .assets import asset_urls
        if [source["url"] for source in sources] != (expected_volumes or asset_urls(raw, url)):
            # A stale scan cannot cover newly discovered or reordered annexes.
            supplement, sources = None, []
    cached = result_cache.cache_path(doc, url, digest, stamp, sources, supplement, (catalog_number, catalog_subject, registered))
    previous = result_cache.read(cached)
    if previous is not None:
        return previous
    try:
        if expected_volumes and not supplement:
            raise ValueError("linked_content_requires_extraction")
        result = normalize(doc, raw, url, digest, stamp, attachment_text=supplement, catalog_number=catalog_number, catalog_subject=catalog_subject, registered=registered)
    except (ValueError, IncompleteInventoryError, subprocess.TimeoutExpired) as exc:
        proof = {"url": url, "sha256": digest, "retrieved_at": stamp,
                 "file": f"blobs/{digest[:2]}/{digest}.gz",
                 "media_type": "application/pdf" if raw.startswith(b"%PDF-") else "text/html"}
        if str(exc) == "pdf_awaiting_transcription" and not sources:
            from .pdf_jobs import enqueue
            enqueue(cached, doc, proof, (catalog_number, catalog_subject, registered))
        doc = {**doc, "official_body_capture": proof}
        if sources:
            doc["attachment_captures"] = sources
        return result_cache.store(cached, doc, str(exc))
    if sources:
        result["attachment_captures"] = sources
        if result["articles"] and supplement:
            result["articles"].append({"number": "anexos", "text": supplement, "history": "unavailable"})
    return result_cache.store(cached, result, "verified")


def enriched(root, documents):
    from .constitutions import with_constitution

    db = sqlite3.connect(f"{database_path(root).resolve().as_uri()}?mode=ro", uri=True, timeout=60)
    try:
        db.execute("BEGIN")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        unique_subjects = unique_unnumbered_subjects(db)
        registrations = unique_registrations(db)
        for doc in documents:
            try:
                updated, state = recover(db, root, doc, has_assets="archives" in tables, has_gazette="gazette_records" in tables, unique_subjects=unique_subjects, registrations=registrations)
            except FileNotFoundError:
                updated, state = doc, "source_archive_missing"
            except (gzip.BadGzipFile, EOFError):
                updated, state = doc, "source_archive_unreadable"
            edition = with_constitution(updated)
            if edition is not updated:
                updated, state = edition, "verified"
            if state not in ("verified", "previously_verified"):
                updated = {**updated, "acquisition_status": state}
            yield updated, state
    finally:
        db.close()


def materialize(root, inventory, destination):
    summary = Counter()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, mode="w", delete=False) as out:
        temporary = Path(out.name)
        try:
            with inventory.open() as source:
                for doc, state in enriched(root, (json.loads(line) for line in source)):
                    summary[state] += 1
                    out.write(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
            out.flush()
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
    return dict(summary)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("inventory", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    print(json.dumps(materialize(args.directory, args.inventory, args.output), sort_keys=True))
