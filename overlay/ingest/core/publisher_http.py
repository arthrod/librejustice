"""Serial same-origin requests for documented public publisher read operations."""
from http.cookiejar import CookieJar
import time
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class PublisherClient:
    agent = "JusticaLivre"
    user_agent = "JusticaLivre/1.0 (+https://github.com/arthrod/librejustice/issues/453)"

    def __init__(self, origin):
        parsed = urlsplit(origin)
        if parsed.scheme != "https" or not parsed.hostname or parsed.netloc != parsed.hostname or parsed.path:
            raise ValueError("publisher origin must be an HTTPS hostname")
        self.origin = origin
        self.open = build_opener(NoRedirect(), HTTPCookieProcessor(CookieJar())).open
        self.last_request = None
        self.interval = 1.0
        self.policy = None

    def _read(self, url, fields):
        if self.last_request is not None:
            time.sleep(max(0, self.last_request + self.interval - time.monotonic()))
        self.last_request = time.monotonic()
        payload = urlencode(fields).encode("ascii") if fields is not None else None
        request = Request(url, data=payload, headers={"User-Agent": self.user_agent})
        with self.open(request, timeout=90) as response:
            if response.status != 200:
                raise ValueError(f"unexpected HTTP {response.status}")
            return response.read()

    def __call__(self, url, fields=None):
        if not url.startswith(self.origin + "/"):
            raise ValueError("foreign publisher origin")
        if self.policy is None:
            try:
                raw = self._read(self.origin + "/robots.txt", None).decode("utf-8-sig")
                if "<html" in raw.lower() or "<!doctype" in raw.lower():
                    raise ValueError("unexpected HTML instead of publisher robots.txt")
            except HTTPError as exc:
                if exc.code not in (404, 410):
                    raise
                raw = ""
            rules = RobotFileParser()
            rules.parse(raw.splitlines())
            rate = rules.request_rate(self.agent)
            self.interval = max(1.0, rules.crawl_delay(self.agent) or 0, rate.seconds / rate.requests if rate else 0)
            self.policy = rules
        if not self.policy.can_fetch(self.agent, url):
            raise PermissionError(f"publisher disallows {url}")
        return self._read(url, fields)
