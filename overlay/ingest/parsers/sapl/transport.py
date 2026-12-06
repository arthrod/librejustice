"""Serial identified acquisition with resumable, URL-bound page receipts."""

from decimal import Decimal
from hashlib import sha256
from math import ceil
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from urllib.robotparser import RobotFileParser

from ..federal.senate_transport import NoRedirect
from .inventory import atomic, inspect, origin, page_url, parse_page, save


STATE_USER_AGENT = "JusticaLivre/1.0 (+https://librejustice.org; https://github.com/arthrod/librejustice/issues)"


def robots_lines(data):
    lines = []
    for original in data.splitlines():
        line = original.partition("#")[0].strip()
        if not line:
            continue
        directive, sep, value = line.partition(":")
        if not sep:
            raise ValueError("unexpected robots response")
        if directive.strip().lower() == "crawl-delay":
            value = value.strip()
            if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
                raise ValueError("invalid robots crawl-delay")
            # urllib.robotparser only accepts integers. Round up within this group.
            line = f"Crawl-delay: {ceil(Decimal(value))}"
        lines.append(line)
    if lines and not any(line.partition(":")[0].strip().lower() in ("user-agent", "sitemap")
                         for line in lines):
        raise ValueError("unrecognized robots response")
    return lines


class Client:
    def __init__(self, uf):
        self.origin = origin(uf)
        self.open = build_opener(NoRedirect()).open
        self.last = None
        self.interval = 1
        self.rules = None

    def _read(self, url):
        parts = urlsplit(url)
        if (parts.scheme, parts.netloc) != ("https", urlsplit(self.origin).netloc):
            raise ValueError("unexpected SAPL origin")
        for attempt in range(3):
            if self.last is not None:
                time.sleep(max(0, self.last + self.interval - time.monotonic()))
            self.last = time.monotonic()
            try:
                req = Request(url, headers={"User-Agent": STATE_USER_AGENT})
                with self.open(req, timeout=60) as response:
                    if response.status != 200:
                        raise ValueError(f"unexpected HTTP {response.status}")
                    return response.read()
            except HTTPError as exc:
                if exc.code not in (408, 500, 502, 503, 504) or attempt == 2:
                    raise
                delay = exc.headers.get("Retry-After")
                if delay and not delay.isdecimal():
                    raise  # Defer to a later run for dated retry instructions.
                time.sleep(max(2 ** attempt, int(delay or 0)))
            except (TimeoutError, URLError):
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)

    def read(self, url):
        if self.rules is None:
            try:
                data = self._read(self.origin + "/robots.txt").decode("utf-8-sig")
                if "<html" in data.lower() or "<!doctype" in data.lower():
                    raise ValueError("unexpected HTML robots response")
            except HTTPError as exc:
                if exc.code not in (404, 410):
                    raise
                data = ""
            rules = RobotFileParser()
            rules.parse(robots_lines(data))
            rate = rules.request_rate("JusticaLivre")
            self.interval = max(1, rules.crawl_delay("JusticaLivre") or 0,
                                rate.seconds / rate.requests if rate else 0)
            self.rules = rules
        if not self.rules.can_fetch("JusticaLivre", url):
            raise PermissionError(f"robots disallows {url}")
        return self._read(url)


def acquire(uf, root):
    client = Client(uf)
    page = 1
    seen = set()
    expected = None
    if (root / "manifest.json").exists():
        # Keep the prior digest evidence, but revoke completion while revalidating.
        save(root / "acquisition-report.json", dict(uf=uf, status="in_progress"))
    try:
        while True:
            url = page_url(uf, page)
            receipt = root / "receipts" / f"{page}.json"
            path = root / f"{page}.json"
            if receipt.exists():
                raw = path.read_bytes()
                if json.loads(receipt.read_bytes()) != dict(url=url, sha256=sha256(raw).hexdigest()):
                    raise ValueError(f"invalid receipt for page {page}")
            else:
                raw = client.read(url)
            total, pages, start, end, rows = parse_page(raw, page)
            if expected is None:
                expected = total, pages
            if expected != (total, pages) or start != len(seen) + 1:
                raise ValueError(f"inconsistent totals or positions on page {page}")
            seen.update(row["id"] for row in rows)
            if len(seen) != end:
                raise ValueError(f"overlapping identities on page {page}")
            if not receipt.exists():
                atomic(path, raw)
                save(receipt, dict(url=url, sha256=sha256(raw).hexdigest()))
            if page == pages:
                break
            page += 1
        hashes = {str(n): json.loads((root / "receipts" / f"{n}.json").read_bytes())["sha256"]
                  for n in range(1, pages + 1)}
        save(root / "manifest.json", dict(uf=uf, count=total, pages=pages,
                                          first_url=page_url(uf, 1), sha256=hashes))
        (root / "acquisition-report.json").unlink(missing_ok=True)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        report, _ = inspect(uf, root)
        report["status"] = "partial"
        report["errors"].append(f"acquisition stopped at page {page}: {exc}")
        save(root / "acquisition-report.json", report)
        raise
