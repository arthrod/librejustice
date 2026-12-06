"""Serial same-origin requests for documented public publisher read operations."""
from http.cookiejar import CookieJar
import json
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

    def __init__(self, origin, *, public_http=False, json_body=False):
        parsed = urlsplit(origin)
        schemes = {"http", "https"} if public_http else {"https"}
        if parsed.scheme not in schemes or not parsed.hostname or parsed.netloc != parsed.hostname or parsed.path:
            raise ValueError("invalid publisher origin or unsupported protocol")
        self.json_body = json_body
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
        headers = {"User-Agent": self.user_agent}
        if fields is not None and self.json_body:
            payload = json.dumps(fields).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(url, data=payload, headers=headers)
        with self.open(request, timeout=90) as response:
            if response.status != 200:
                raise ValueError(f"unexpected HTTP {response.status}")
            limit = 64 * 1024 * 1024
            data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError("publisher response exceeds 64 MiB")
            return data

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
