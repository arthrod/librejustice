"""Recover archived official Presidency publications and their linked annex originals."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import hashlib
from html import unescape
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import urlopen

from .annex_sources import Links
from .annexes import blob, digest

MONTHS = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()


# Unnumbered acts share dates. The unique budget amount is independently
# checked against the official publication before following a PDF link.
UNNUMBERED = {
    "1991-09-23;seq-sf-1": ("292", "7.592.140.000"),
    "1991-10-24;seq-sf-4": ("334", "2.478.298.000"),
    "1996-11-18;seq-sf-14": ("4750", "135.997.895"),
}


class PublicationAssets(Links):
    def handle_starttag(self, name, attrs):
        super().handle_starttag(name, attrs)
        src = dict(attrs).get("src")
        if name == "img" and src and urlsplit(src).path.rsplit("/", 1)[-1].lower() != "brastra.gif":
            self.links.append(src)


def publication_assets(raw, page):
    parser = PublicationAssets()
    parser.feed(raw.decode("cp1252", errors="replace"))
    media = {".pdf": "application/pdf", ".gif": "image/gif", ".jpg": "image/jpeg",
             ".jpeg": "image/jpeg", ".png": "image/png"}
    result = {}
    for ref in parser.links:
        url = urljoin(page, ref.replace(chr(92), "/"))
        mime = media.get(Path(urlsplit(url).path).suffix.lower())
        if mime:
            result[url] = mime
    return result


class ArchiveTransport:
    def __init__(self, spacing=2):
        self.spacing = spacing
        self.lock = Lock()
        self.next_request = 0.0

    def __call__(self, url):
        for attempt in range(3):
            with self.lock:
                sleep(max(0, self.next_request - monotonic()))
                self.next_request = monotonic() + self.spacing
            try:
                with urlopen(url, timeout=35) as response:
                    return response.read()
            except HTTPError as error:
                if error.code not in {429, 502, 503, 504} or attempt == 2:
                    raise
                delay = error.headers.get("Retry-After", "")
                backoff = int(delay) if delay.isdecimal() else 15 * (attempt + 1)
            except URLError:
                if attempt == 2:
                    raise
                backoff = 15 * (attempt + 1)
            with self.lock:
                self.next_request = max(self.next_request, monotonic() + backoff)


read = ArchiveTransport()


def archived(url, archive, mime, excluded=(), catalogue=None):
    parsed = urlsplit(url)
    if parsed.hostname not in {"planalto.gov.br", "www.planalto.gov.br"} or not parsed.path.lower().startswith("/ccivil_03/"):
        raise ValueError("unexpected Presidency source")
    query = urlencode({"url": url, "output": "json", "filter": "statuscode:200",
                       "fl": "timestamp,original,mimetype,digest"})
    index_url = "https://web.archive.org/cdx/search/cdx?" + query
    index = (archive / catalogue["capture_path"]).read_bytes() if catalogue else read(index_url)
    if catalogue and digest(index) != catalogue["sha256"]:
        raise ValueError("archived Presidency catalogue digest changed")
    records = json.loads(index)
    for timestamp, original, content_type, checksum in reversed(records[1:]):
        origin = urlsplit(original)
        if origin.hostname not in {"planalto.gov.br", "www.planalto.gov.br"} or origin.path.lower() != parsed.path.lower():
            continue
        if checksum in excluded or content_type != mime or not re.fullmatch(r"[A-Z2-7]{32}", checksum):
            continue
        if not re.fullmatch(r"\d{14}", timestamp):
            continue
        replay = f"https://web.archive.org/web/{timestamp}id_/{original}"
        data = read(replay)
        if base64.b32encode(hashlib.sha1(data).digest()).decode() != checksum:
            raise ValueError("historical archive checksum mismatch")
        if mime == "application/pdf" and not data.startswith(b"%PDF-"):
            raise ValueError("archived attachment is not PDF")
        signatures = {"image/gif": (b"GIF87a", b"GIF89a"), "image/jpeg": (b"\xff\xd8\xff",),
                      "image/png": (b"\x89PNG\r\n\x1a\n",)}
        if mime in signatures and not data.startswith(signatures[mime]):
            raise ValueError("archived image signature mismatch")
        return data, dict(source_url=original, media_type=mime, archive_url=replay, timestamp=timestamp,
                          archive_sha1_base32=checksum, catalogue=dict(source_url=index_url, **blob(archive, index)),
                          **blob(archive, data))
    raise ValueError("no historical capture of official URL")


def collect(identifier, archive, previous=None):
    match = re.fullmatch(r"urn:lex:br:federal:decreto:(198\d-\d\d-\d\d);(\d+)", identifier)
    key = identifier.removeprefix("urn:lex:br:federal:decreto:")
    if match:
        day, number = date.fromisoformat(match[1]), match[2]
        parent_path = f"decreto/1980-1989/d{number}.htm"
        number_pattern = r"n[^\d]{0,12}" + f"{int(number):,}".replace(",", r"[.]?")
        amount = None
    elif key in UNNUMBERED:
        day = date.fromisoformat(key[:10])
        code, amount = UNNUMBERED[key]
        parent_path = f"dnn/anterior_a_2000/{day.year}/dnn{code}.htm"
        number_pattern = ""
    else:
        return None
    page = "https://www.planalto.gov.br/ccivil_03/" + parent_path
    row = dict(id=identifier, landing_url=page, sources=[], assets=[], errors=[])
    prior = {urlsplit(s["source_url"]).path.lower(): s for key in ("sources", "assets") for s in (previous or {}).get(key, [])}

    def get(url, mime):
        retained = prior.get(urlsplit(url).path.lower())
        if retained:
            raw = (archive / retained["capture_path"]).read_bytes()
            if digest(raw) != retained["sha256"]:
                raise ValueError("cached Presidency bytes changed")
            return raw, retained
        return archived(url, archive, mime)

    try:
        raw, parent = get(page, "text/html")
        excluded = set()
        for edition in range(4):
            row["sources"].append(parent)
            plain = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", raw.decode("cp1252", errors="replace")))).lower()
            date_pattern = rf"0?{day.day}(?:º|o|°)?\s+de\s+{MONTHS[day.month-1]}\s+de\s+{day.year}"
            if not re.search(rf"decreto\s+{number_pattern}\s*,?\s*de\s+{date_pattern}", plain):
                raise ValueError("official heading does not match act number and date")
            if amount and amount not in plain:
                raise ValueError("unnumbered act appropriation does not match the archived publication")
            attachments = publication_assets(raw, page)
            if attachments:
                break
            excluded.add(parent["archive_sha1_base32"])
            if edition < 3:
                raw, parent = archived(page, archive, "text/html", excluded, parent["catalogue"])
        if not attachments:
            raise ValueError("no linked annex in archived official publication")
        for url, media in attachments.items():
            try:
                _, asset = get(url, media)
                row["assets"].append(asset)
            except (OSError, ValueError) as exc:
                row["errors"].append({"url": url, "reason": str(exc)})
    except (OSError, ValueError) as exc:
        row["errors"].append({"url": page, "reason": str(exc)})
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--retry", action="store_true")
    args = parser.parse_args()
    state = args.archive / "presidency"
    state.mkdir(parents=True, exist_ok=True)

    def capture(identifier):
        path = state / (digest(identifier.encode()) + ".json")
        previous = json.loads(path.read_text()) if path.is_file() else None
        if previous and (not args.retry or not previous["errors"]):
            return
        record = collect(identifier, args.archive, previous)
        if record:
            with NamedTemporaryFile(mode="w", dir=state, delete=False) as f:
                json.dump(record, f, ensure_ascii=False)
            Path(f.name).replace(path)
    with args.receipts.open() as src, ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(capture, (r["id"] for r in map(json.loads, src) if r["status"] == "unresolved")))


if __name__ == "__main__":
    main()
