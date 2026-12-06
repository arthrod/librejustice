"""Verify prospective Tier A recoveries against preserved publisher artifacts."""
from datetime import datetime
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET
import zlib
from zipfile import BadZipFile
from urllib.parse import quote, urljoin, urlsplit

from overlay.ingest.core.runner import IncompleteInventoryError
from overlay.ingest.parsers.sp_estadual import acquire, alesp, assets, budget_grid, budgets, finance_parts
from overlay.ingest.parsers.sp_estadual.normalize import fold, normalize
from overlay.ingest.parsers.sp_estadual.office import office_text
from overlay.ingest.parsers.sp_estadual.transcribe import extract


def read_capture(path, digest):
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("invalid_capture_sha")
    try:
        with gzip.open(path) as stream:
            raw = stream.read()
    except (OSError, EOFError, zlib.error) as exc:
        raise ValueError("missing_capture_file") from exc
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("source_digest_mismatch")
    return raw


def require_provisions(row):
    # Repeal notices frequently contain the act's entire ementa, a law number
    # and an operative verb. Count a surviving article or paragraph of the law.
    for line in row["text"].splitlines():
        match = re.match(r"^(?:art(?:igo|\.)\s*(?:\d+|[uú]nico)|§\s*\d+|par[aá]grafo [uú]nico)[.º°o]*\s+(?:[-–—:]\s*)?(.+)",
                         line.strip(), re.I)
        if match and not re.match(r"(?:revogad[oa]|vetad[oa])\b", match[1], re.I) and len(match[1].split()) >= 3:
            return
    raise ValueError("no_verified_operative_provision")


# The 1925 register distinguishes three laws numbered 2.083 on the same day.
# This print omits the register suffix -A. Its district of Presidente Wenceslau
# (not the Brasital concession or the assessors' posts) identifies record 71564.
_REVIEWED_CAPTION = (
    "71564", "lei", "1925-12-12", "2083",
    "https://www.al.sp.gov.br/repositorio/legislacao/lei/1925/lei-2083A-12.12.1925.html",
    "1d57ee19618ad3fc51f5cc851ab35cb2aa9c66c7eaad4101e8bde77ca946d156",
)


class CaptureVerifier:
    """All reads are local. Reconstruct the law independently of edition text."""

    def __init__(self, root):
        self.root = Path(root)
        self.listings = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.listings = None

    def catalog(self, identifier):
        if self.listings is None:
            self.listings = {}
            for path in sorted((self.root / "listing").glob("*.json.gz")):
                with gzip.open(path) as stream:
                    for row in json.load(stream)["content"]:
                        self.listings[str(row["idNorma"])] = row
        records = []
        if identifier in self.listings:
            records.append(self.listings[identifier])
        path = self.root / "detail" / identifier[-2:] / (identifier + ".json.gz")
        if path.exists():
            with gzip.open(path) as stream:
                detail = json.load(stream)
            if str(detail.get("idNorma")) != identifier:
                raise ValueError("detail_identity_mismatch")
            records.append(detail)
        return records

    def finance_volumes(self, catalog, url):
        if urlsplit(url).hostname != "portal.fazenda.sp.gov.br":
            raise ValueError("unverified_source_url")
        # Read only archived Finance catalog XML; the acquisition loader can fetch missing files.
        if "plurianual" not in fold(catalog.get("dsEmenta") or ""):
            archives = {}
            for key in ("LOA", "LDO"):
                path = self.root / "finance" / (key + ".xml.gz")
                if path.is_file():
                    with gzip.open(path) as stream:
                        entries = ET.parse(stream).findall(".//{*}properties")
                    archives[key] = [(node.findtext("{*}Name"), urljoin(budgets.HOST, quote(node.findtext("{*}ServerRelativeUrl"))))
                                     for node in entries]
            if url in budgets.candidates(catalog, archives):
                return [], None
        dates = re.search(r"\b(20\d{2})\s*[-–]\s*(20\d{2})\b", catalog.get("dsEmenta") or "")
        if dates:
            origin = budgets.HOST + f"/servicos/planejamento/Paginas/ppa{dates[1]}-{dates[2]}.aspx"
            for path in sorted((self.root / "finance/listings").glob("*.html.gz")):
                digest = path.name.removesuffix(".html.gz")
                raw = read_capture(path, digest)
                group = finance_parts.volume_set(raw, origin, str(catalog["nuNorma"]), catalog["data"][-4:])
                if group and group[0] == url:
                    return group[1], {"url": origin, "sha256": digest, "file": str(path.relative_to(self.root)),
                                      "media_type": "text/html"}
        raise ValueError("unverified_source_url")

    def supplements(self, expected, claims):
        if not expected:
            return None, []
        if not isinstance(claims, list) or [item.get("url") for item in claims] != expected:
            raise ValueError("linked_content_requires_extraction")
        texts, proofs = [], []
        for sequence, (url, item) in enumerate(zip(expected, claims), 1):
            address = urlsplit(url)
            if address.scheme not in {"http", "https"} or not (address.hostname or "").endswith(".sp.gov.br"):
                raise ValueError("unverified_attachment_origin")
            file = assets.asset_path(url)
            payload = read_capture(self.root / file, item.get("sha256"))
            mime = assets.media_type(payload, url)
            if mime != item.get("media_type"):
                raise ValueError("attachment_media_mismatch")
            if re.search(r"\.(?:docx?|xlsx?|xlsm|csv|ods|odt|zip)$", address.path, re.I):
                text, method = office_text(payload, address.path)
            elif mime.startswith("image/"):
                # A previous OCR status is neither an extraction nor a reason to
                # skip deterministic glyph-grid replay against the original image.
                grid = budget_grid.read(payload)
                if grid is None or grid["unknown_cells"]:
                    raise ValueError("attachment_requires_reviewed_transcription")
                text, method = grid["text"], "publisher_budget_grid"
            elif mime == "application/pdf":
                text, method = extract(payload, defer_pdf_ocr=True)
            else:
                raise ValueError("unsupported_attachment_media")
            if not text.strip():
                raise ValueError("empty_attachment_text")
            proofs.append(dict(url=url, file=str(file), sha256=item["sha256"], media_type=mime,
                               status="transcribed", retrieved_at=item.get("retrieved_at"),
                               extraction_method=method, sequence=sequence))
            texts.append(text)
        return "\n\n".join(texts), proofs

    def replay(self, base, edition, *, acquisition=False):
        identifier = base["id_norma"]
        if not isinstance(identifier, str) or not re.fullmatch(r"\d+", identifier) or edition.get("id_norma") != identifier:
            raise ValueError("edition_identity_conflict")
        capture = edition.get("capture") or {}
        url = edition.get("source_url")
        if not isinstance(url, str) or urlsplit(url).scheme not in {"https", "http"}:
            raise ValueError("unverified_source_url")
        digest = capture.get("sha256")
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("invalid_capture_sha")
        stamp = capture.get("retrieved_at") or edition.get("fetched_at")
        if not isinstance(stamp, str):
            raise ValueError("missing_capture_timestamp")
        try:
            datetime.fromisoformat(stamp)
        except ValueError as exc:
            raise ValueError("invalid_capture_timestamp") from exc
        raw = read_capture(self.root / "blobs" / digest[:2] / (digest + ".gz"), digest)
        pdf = raw.startswith(b"%PDF-")
        claimed_media = capture.get("media_type")
        if not (acquisition and claimed_media is None) and claimed_media != ("application/pdf" if pdf else "text/html"):
            raise ValueError("capture_media_mismatch")
        records = self.catalog(identifier)
        if not records:
            raise ValueError("unverified_source_url")
        expected = None
        volume_listing = None
        linked = any(url in acquire.source_urls(record) for record in records)
        if not linked:
            inferred = any(url in acquire.dated_alternatives(record, acquire.source_urls(record)) for record in records)
            if not (inferred and acquire.linked_ficha(raw) == identifier):
                expected, volume_listing = self.finance_volumes(records[0], url)
        catalog_number = None
        for record in records:
            suffix = str(record.get("dsComplementoNorma") or "").strip()
            if (record.get("urlIntegraListaPesquisa") == url and str(record.get("nuNorma")) == base["number"]
                    and base["number"] != "0" and re.fullmatch("[A-Za-z]+", suffix)):
                catalog_number = base["number"] + "-" + suffix
                break
        if ((identifier, base["doc_type"], base["date"], base["number"], url, digest) == _REVIEWED_CAPTION
                and linked and "presidente wenceslau" in fold(base["text"])):
            catalog_number = base["number"]
        try:
            if expected is None:
                expected = assets.asset_urls(raw, url)
            supplement, sources = self.supplements(expected, edition.get("attachment_captures"))
            row = normalize(base, raw, url, digest, stamp, catalog_number=catalog_number,
                            attachment_text=supplement, defer_pdf_ocr=True)
        except IncompleteInventoryError as exc:
            raise ValueError(str(exc)) from exc
        except subprocess.TimeoutExpired as exc:
            raise ValueError("capture_extraction_timeout") from exc
        except (OSError, ET.ParseError, BadZipFile, KeyError, IndexError) as exc:
            raise ValueError("unreadable_capture_content") from exc
        # normalize verifies a PDF's signed heading against the inventory. Its
        # output title is the inventory abstract, which may cite another law.
        kind, number, date = (None, None, None) if pdf else alesp._extract_title_meta(row["title"])
        if (kind and kind != base["doc_type"]) or (number and number != base["number"]) or (date and date != base["date"]):
            raise ValueError("capture_heading_identity_conflict")
        require_provisions(row)
        if sources:
            row["attachment_captures"] = sources
            if row["articles"]:
                row["articles"].append({"number": "anexos", "text": supplement, "history": "unavailable"})
        if volume_listing:
            row["attachment_listing_capture"] = volume_listing
        return row
