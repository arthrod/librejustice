"""Serial, identified, same-origin LegIn acquisition with reviewed publisher policy."""

from datetime import datetime, timezone
from gzip import GzipFile
from hashlib import sha256
from io import BytesIO
from http.client import IncompleteRead
from pathlib import Path
import json
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from urllib.robotparser import RobotFileParser

from .senate_transport import NoRedirect

ORIGIN = "https://www2.camara.leg.br"
AGENT = "JusticaLivre/1.0 (+https://github.com/arthrod/librejustice)"
TERMS = ORIGIN + "/termo-de-uso-e-politica-de-privacidade"

REVIEWED_TERMS = "f841477a779d05c4ce4001715650e4773ee5411d5d4d49fbcdb4c716e9ade49c"
REVIEWED_ROBOTS = "b725bf41f0e293419518714b83edb1c2de6728c5156cba037b848ab0788bee8f"


def digest(raw):
    return sha256(raw).hexdigest()


def read_blob(source, receipts, url):
    receipt = receipts[url]
    key = receipt["sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", key):
        raise ValueError("invalid receipt hash")
    raw = (source / key).read_bytes()
    if digest(raw) != key or len(raw) != receipt["bytes"]:
        raise ValueError(f"receipt mismatch for {url}")
    return raw


class TruncatedTransfer(ValueError):
    """A prefix of a response is evidence only."""


def check_status(url, receipt):
    if receipt.get("transfer_error"):
        raise TruncatedTransfer(f"incomplete HTTP response for {url}")
    status = receipt.get("status", 200)
    if status in (404, 410):
        raise HTTPError(url, status, "frozen negative response", {}, None)
    if status != 200:
        raise ValueError(f"unexpected receipt status for {url}: {status}")


def replay_get(source, receipts, url):
    raw = read_blob(source, receipts, url)
    check_status(url, receipts[url])
    return raw


class Capture:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "receipts.json"
        self.rows = json.loads(self.path.read_bytes()) if self.path.exists() else {}
        self.open = build_opener(NoRedirect()).open
        self.last = 0
        self.interval = 2
        self.stopped = False
        self.rules = None

    def _request(self, url, refresh=False):
        if urlsplit(url).scheme != "https" or urlsplit(url).netloc != "www2.camara.leg.br":
            raise PermissionError("outside Câmara origin")
        if url in self.rows and not refresh:
            return replay_get(self.directory, self.rows, url)
        if self.stopped:
            raise PermissionError("publisher access stopped")
        time.sleep(max(0, self.last + self.interval - time.monotonic()))
        try:
            try:
                response = self.open(Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip"}), timeout=45)
            except HTTPError as exc:
                if exc.code not in (404, 410):
                    if exc.code in {401, 403, 429, 503}:
                        self.stopped = True
                    raise
                response = exc
            with response:
                status = response.getcode()
                if status not in (200, 404, 410):
                    raise ValueError(f"unexpected status {status}")
                transfer_error = None
                try:
                    raw = response.read(64 * 1024**2 + 1)
                except IncompleteRead as exc:
                    raw = exc.partial
                    transfer_error = "incomplete_read"
                if response.headers.get("Content-Length") and len(raw) != int(response.headers["Content-Length"]):
                    transfer_error = "content_length_mismatch"
                if len(raw) > 64 * 1024**2:
                    raise ValueError("capture exceeds 64 MiB")
                encoding = response.headers.get("Content-Encoding", "identity").lower()
                if encoding == "gzip" and not transfer_error:
                    with GzipFile(fileobj=BytesIO(raw)) as decoded:
                        raw = decoded.read(64 * 1024**2 + 1)
                    if len(raw) > 64 * 1024**2:
                        raise ValueError("decoded capture exceeds 64 MiB")
                elif encoding not in {"gzip", "identity"}:
                    raise ValueError(f"unexpected content encoding {encoding}")
                mime = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
        finally:
            self.last = time.monotonic()
        key = digest(raw)
        (self.directory / key).write_bytes(raw)
        self.rows[url] = dict(sha256=key, bytes=len(raw), content_type=mime, status=status,
                              fetched_at=datetime.now(timezone.utc).isoformat())
        if transfer_error:
            self.rows[url]["transfer_error"] = transfer_error
        pending = self.path.with_suffix(".tmp")
        pending.write_text(json.dumps(self.rows, indent=2, sort_keys=True) + "\n")
        pending.replace(self.path)
        check_status(url, self.rows[url])
        return raw

    def preflight(self):
        self.rules = None
        raw = self._request(ORIGIN + "/robots.txt", refresh=True)
        # The reviewed wildcard and end-anchor patterns are not supported by
        # urllib.robotparser. Pin these rules and restrict paths independently.
        if digest(raw) != REVIEWED_ROBOTS:
            raise PermissionError("Câmara robots changed: review before acquisition")
        rules = RobotFileParser()
        rules.parse(raw.decode().splitlines())
        if not rules.can_fetch("JusticaLivre", TERMS):
            raise PermissionError(TERMS)
        terms = self._request(TERMS, refresh=True)
        if digest(terms) != REVIEWED_TERMS:
            raise PermissionError("Câmara terms changed: review before acquisition")

        self.rules = rules

    def get(self, url):
        if self.rules is None:
            raise PermissionError("publisher policy has not been verified")
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.netloc != "www2.camara.leg.br"
                or parts.query or parts.fragment
                or not re.fullmatch(r"/legin/fed/[A-Za-z0-9_./-]+", parts.path)
                or ".." in parts.path or not self.rules.can_fetch("JusticaLivre", url)
                or re.search(r"search_form$|sendto_form$|login_form|folder_factories$|folder_contents$", parts.path)):
            raise PermissionError(f"outside permitted LegIn paths: {url}")
        return self._request(url)
