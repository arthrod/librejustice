"""Archive municipality-hosted annexes linked by the official act and PDE index."""
import argparse
from contextlib import closing
import hashlib
from html.parser import HTMLParser
import json
import mimetypes
from pathlib import Path
import re
import sqlite3
import time
import zlib
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, quote, unquote, urlencode, urljoin, urlsplit, urlunsplit

from overlay.ingest.parsers.sp_municipal import full_text, parser

PDE_INDEX = "https://gestaourbana.prefeitura.sp.gov.br/marco-regulatorio/plano-diretor/arquivos/"
ZONE_INDEX = "https://gestaourbana.prefeitura.sp.gov.br/marco-regulatorio/zoneamento/arquivos/"
ZONE_2A = "https://legislacao.prefeitura.sp.gov.br/wp-content/uploads/2016/05/QUADRO_2A.pdf"
ATTACHMENT_VERSION = 2
PLP_ATTACHMENT_VERSION = 4
MIME = {
    ".pdf": "application/pdf", ".doc": "application/msword", ".xls": "application/vnd.ms-excel",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".odt": "application/vnd.oasis.opendocument.text", ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".kmz": "application/vnd.google-earth.kmz", ".kml": "application/vnd.google-earth.kml+xml",
    ".zip": "application/zip", ".7z": "application/x-7z-compressed", ".rar": "application/vnd.rar",
    ".rtf": "application/rtf", ".dwg": "image/vnd.dwg", ".tiff": "image/tiff", ".tif": "image/tiff",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".csv": "text/csv",
}
ANEXO = re.compile(r"anexo|quadro|mapa|planta", re.I)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.href = None
        self.label = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.label = []

    def handle_data(self, data):
        if self.href:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.links.append((self.href, " ".join("".join(self.label).split())))
            self.href = None


def plp_edition(url):
    location = urlsplit(url)
    return (location.scheme == "https" and location.netloc == "plpconsulta.saopaulo.sp.leg.br"
            and location.path.lower() in {"/forms/mostrararquivo", "/forms/mostrararquivo.aspx"})


def plp_annex(base, target):
    if not plp_edition(base) or not plp_edition(target):
        return False
    def fields(url):
        return {k.upper(): [v.upper() for v in values] for k, values in parse_qs(urlsplit(url).query).items()}
    parent, annex = fields(base), fields(target)
    return (annex.get("DOCUMENTO") == ["ANEXO"] and len(annex.get("ANEXO", [])) == 1
            and all(len(parent.get(k, [])) == 1 and parent[k] == annex.get(k) for k in ("TIPO", "NUMERO", "ANO")))


def files(data, base, *, pde_index=False):
    links = Links()
    links.feed(data.decode("utf-8", errors="replace"))
    out = {}
    for href, title in links.links:
        target = urljoin(base, href.strip())
        if plp_annex(base, target):
            out.setdefault(target, title or "Anexo")
            continue
        u = urlsplit(target)
        host = u.hostname or ""
        if u.scheme not in {"https", "http"} or not (host == "prefeitura.sp.gov.br" or host.endswith(".prefeitura.sp.gov.br")):
            continue
        path = unquote(u.path)
        url = urlunsplit(("https", host, quote(path, safe="/"), u.query, ""))
        if url == PDE_INDEX and not pde_index:
            out[url] = title
            continue
        explicit_annex = host == "legislacao.prefeitura.sp.gov.br" and "/anexo/" in path.lower()
        if not explicit_annex and Path(path).suffix.lower() not in MIME:
            continue
        if pde_index:
            if not ("/PDE_lei_final_aprovada/MAPAS/MAPAS ASSINADOS/" in path
                    or "/PDE_lei_final_aprovada/QUADROS/PDF/" in path or re.search(r"/Mapa04_ZEIS\d*\.pdf$", path, re.I)):
                continue
        elif "/anexo/" not in path.lower() and not ANEXO.search(path + " " + title):
            continue
        out.setdefault(url, title or Path(path).name)
    return out


def zoning_schedule(captures):
    from overlay.ingest.parsers.sp_municipal import pdf_text
    index = captures.read(ZONE_INDEX)
    links = Links()
    links.feed(index.decode("utf-8", errors="replace"))
    hrefs = {urljoin(ZONE_INDEX, href) for href, label in links.links if label.upper() == "PDF"}
    target = "https://gestaourbana.prefeitura.sp.gov.br/wp-content/uploads/2016/03/003-QUADRO_2A_FINAL.pdf"
    if target not in hrefs:
        raise ValueError("Zoning index no longer identifies Quadro 2A")
    original = captures.read(target)
    first = " ".join(pdf_text.embedded(original)[0].upper().split())
    if not re.search(r"ANEXO INTEGRANTE DA LEI N[º°] 16\.402, DE 22 DE MARÇO DE 2016", first) or "QUADRO 2A" not in first:
        raise ValueError("Zoning PDF does not identify the law, edition and schedule")
    return target, original, {"replaces_missing_link": ZONE_2A, "publisher_index": ZONE_INDEX,
                              "index_sha256": hashlib.sha256(index).hexdigest()}


def gazette_pages(raw, captures):
    """Keep the official Gazette leaf, which may also contain unrelated acts."""
    from io import BytesIO
    from pypdf import PdfReader
    from overlay.ingest.parsers.sp_municipal import plp
    markup = raw.decode("utf-8-sig")
    if "observacao" not in markup.casefold():
        return [], [], []
    links = Links()
    links.feed(plp.region(markup, "Observacao"))
    pages, unresolved, failures = [], [], []
    seen = set()
    for cited_url, title in links.links:
        parsed = urlsplit(cited_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            continue
        if parsed.hostname not in {"www.imprensaoficial.com.br", "diariooficial.imprensaoficial.com.br",
                                   "diariooficial.prefeitura.sp.gov.br"} or cited_url in seen:
            continue
        seen.add(cited_url)
        reference = {"cited_url": cited_url, "title": title}
        query = {key.lower(): value for key, value in parse_qs(parsed.query).items()}
        path = unquote(query.get("link", [""])[0])
        if (parsed.hostname != "www.imprensaoficial.com.br" or not parsed.path.lower().startswith(("/do/", "/portalio/do/"))
                or not re.fullmatch(r"/\d{4}/[^?#]+/pag_\d+_[a-z0-9]+\.pdf", path, re.I)
                or ".." in path.split("/")):
            unresolved.append(reference)
            continue
        url = "https://www.imprensaoficial.com.br/DO/GatewayPDF.aspx?" + urlencode({"link": path})
        try:
            data = captures.read(url)
            if not data.startswith(b"%PDF-") or len(PdfReader(BytesIO(data)).pages) != 1:
                raise ValueError("Expected one official Gazette page")
            pages.append({**reference, "source_url": url, "media_type": "application/pdf",
                          "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                          "capture_path": str(captures.path(url).relative_to(captures.directory.parent))})
        except Exception as exc:
            failures.append({**reference, "source_url": url, "error": str(exc)})
    return pages, unresolved, failures


def capture_act(doc, captures):
    url = doc["source_url"]
    raw = captures.read(url)
    if hashlib.sha256(raw).hexdigest() != doc["capture"]["sha256"]:
        raise ValueError("Published act capture has changed")
    failures = []
    indexes = []
    if doc["capture"].get("media_type") == "application/pdf":
        permalink = doc.get("prefeitura_inventory_url") or doc.get("original_facsimile", {}).get("prefeitura_url")
        if not permalink:
            raise ValueError("Missing Prefeitura inventory permalink for the scanned act")
        targets = {}
        for index_url in full_text.prefeitura_urls({"source_url": permalink}):
            try:
                index_data = captures.read(index_url)
                targets.update(files(index_data, index_url))
                indexes.append({"source_url": index_url, "sha256": hashlib.sha256(index_data).hexdigest()})
            except Exception as exc:
                failures.append({"source_url": index_url, "error": str(exc)})
    else:
        targets = files(raw, url)
    if PDE_INDEX in targets:
        del targets[PDE_INDEX]
        try:
            index_targets = files(captures.read(PDE_INDEX), PDE_INDEX, pde_index=True)
            if not index_targets:
                raise ValueError("Published PDE index contains no signed annex links")
            targets.update(index_targets)
        except Exception as exc:
            failures.append({"source_url": PDE_INDEX, "error": str(exc)})
    items = []
    for target, title in targets.items():
        try:
            provenance = {}
            try:
                data = captures.read(target)
            except parser.IncompleteInventoryError:
                if target != ZONE_2A or doc["id"] != "urn:jl:sp_municipal:lei:2016-03-22;16402":
                    raise
                target, data, provenance = zoning_schedule(captures)
            path = unquote(urlsplit(target).path)
            mime = MIME.get(Path(path).suffix.lower()) or mimetypes.guess_type(path)[0] or "application/octet-stream"
            if data.startswith(b"%PDF-"):
                mime = "application/pdf"
            if not data or data.lstrip()[:20].lower().startswith((b"<html", b"<!doctype")):
                raise ValueError("Expected attachment, received empty bytes or HTML")
            if mime == "application/pdf" and not data.startswith(b"%PDF-"):
                raise ValueError("Expected PDF")
            items.append({**provenance, "source_url": target, "title": title, "media_type": mime,
                          "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                          "capture_path": str(captures.path(target).relative_to(captures.directory.parent))})
        except Exception as exc:
            failures.append({"source_url": target, "error": str(exc)})
    publication = {}
    if plp_edition(url):
        pages, unresolved, errors = gazette_pages(raw, captures)
        publication = {"gazette_pages": pages, "gazette_references": unresolved, "gazette_failures": errors}
    return {**publication, "resolver_version": PLP_ATTACHMENT_VERSION if plp_edition(url) else ATTACHMENT_VERSION, "id": doc["id"], "source_url": url, "source_sha256": doc["capture"]["sha256"],
            "attachments": items, "failures": failures, **({"publisher_indexes": indexes} if indexes else {})}


def ledger_docs(path, follow):
    seen = set()
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        while True:
            with db:
                db.execute("BEGIN")
                keys = db.execute("SELECT id FROM acts WHERE status='full_text'").fetchall()
                pending = db.execute("SELECT 1 FROM acts WHERE status='pending' LIMIT 1").fetchone()
            for (key,) in keys:
                if key in seen:
                    continue
                record = db.execute("SELECT body,item FROM acts WHERE id=? AND status='full_text'", (key,)).fetchone()
                if not record:
                    continue
                body, item = record
                doc = json.loads(zlib.decompress(body))
                if doc.get("capture", {}).get("media_type") == "application/pdf":
                    doc["prefeitura_inventory_url"] = json.loads(item)["source_url"]
                seen.add(key)
                yield doc
            if not follow or not pending:
                break
            time.sleep(15)


def source_docs(args):
    if args.ledger:
        yield from ledger_docs(args.ledger, args.follow)
    else:
        with args.inventory.open() as stream:
            yield from map(json.loads, stream)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    inputs = cli.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--inventory", type=Path)
    inputs.add_argument("--ledger", type=Path, help="Read completed full texts from acquisition SQLite")
    cli.add_argument("--follow", action="store_true", help="Read new ledger completions until no acts are pending")
    cli.add_argument("--state", type=Path, required=True)
    cli.add_argument("--act", action="append", help="Process only this normalized ID")
    args = cli.parse_args()
    if args.follow and not args.ledger:
        cli.error("--follow requires --ledger")
    captures = full_text.Captures(args.state / "captures", parser._fetch_bytes)
    missing = set(args.act or ())
    failed = False
    for doc in source_docs(args):
        if args.act and doc["id"] not in missing:
            continue
        if doc.get("availability") != "full_text" or doc.get("capture", {}).get("media_type") not in ("text/html", "application/pdf"):
            continue
        missing.discard(doc["id"])
        key = hashlib.sha256(doc["id"].encode()).hexdigest()
        receipt = args.state / "attachments" / key[:2] / (key + ".json")
        if receipt.is_file():
            previous = json.loads(receipt.read_text())
            if (previous.get("resolver_version") == (PLP_ATTACHMENT_VERSION if plp_edition(doc["source_url"]) else ATTACHMENT_VERSION)
                    and previous["source_sha256"] == doc["capture"]["sha256"] and not previous["failures"]
                    and not previous.get("gazette_failures")):
                continue
        try:
            result = capture_act(doc, captures)
        except Exception as exc:
            result = {"resolver_version": ATTACHMENT_VERSION, "id": doc["id"], "source_url": doc["source_url"],
                      "source_sha256": doc["capture"]["sha256"],
                      "attachments": [], "failures": [{"source_url": doc["source_url"], "error": str(exc)}]}
        receipt.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", dir=receipt.parent, delete=False) as temp:
            json.dump(result, temp, ensure_ascii=False)
        Path(temp.name).replace(receipt)
        failed |= bool(result["failures"] or result.get("gazette_failures"))
        print(doc["id"], len(result["attachments"]), "captured,", len(result["failures"]), "failed", flush=True)
    return int(failed or bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
