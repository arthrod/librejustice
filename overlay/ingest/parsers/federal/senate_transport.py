"""Identified, serial HTTP client for official Brazilian Senate inventory requests."""

import re
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

ORIGIN = "https://legis.senado.leg.br"
AGENT = "JusticaLivre"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class SenateClient:
    origin = ORIGIN
    minimum_interval = 1.0

    def __init__(self, contact):
        if not re.fullmatch(r"[^\s@()<>]+@[^\s@()<>]+\.[^\s@()<>]+", contact):
            raise ValueError("supply a contact email for the publisher")
        self.user_agent = f"{AGENT}/1.0 (+mailto:{contact})"
        self.open = build_opener(NoRedirect()).open
        self.policy = None
        self.interval = self.minimum_interval
        self.last = None

    def read(self, url):
        if self.last is not None:
            time.sleep(max(0, self.last + self.interval - time.monotonic()))
        self.last = time.monotonic()
        with self.open(Request(url, headers={"User-Agent": self.user_agent}), timeout=90) as response:
            if response.status != 200:
                raise ValueError(f"unexpected HTTP {response.status} for {url}")
            return response.read()

    def __call__(self, url):
        if urlsplit(url).scheme != "https" or urlsplit(url).netloc != urlsplit(self.origin).netloc:
            raise ValueError("not the configured publisher HTTPS origin")
        if self.policy is None:
            rules = RobotFileParser()
            try:
                data = self.read(self.origin + "/robots.txt").decode("utf-8-sig")
                if "<html" in data.lower() or "<!doctype" in data.lower():
                    raise ValueError("unexpected HTML in publisher robots response")
            except HTTPError as exc:
                if exc.code not in (404, 410):
                    raise
                data = ""
            rules.parse(data.splitlines())
            rate = rules.request_rate(AGENT)
            self.interval = max(self.minimum_interval, rules.crawl_delay(AGENT) or 0, rate.seconds / rate.requests if rate else 0)
            self.policy = rules
        if not self.policy.can_fetch(AGENT, url):
            raise PermissionError(f"publisher disallows {url}")
        return self.read(url)
