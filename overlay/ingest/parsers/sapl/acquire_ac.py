"""Bounded serial capture of Acre's pre-drawn official Tier A queue."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import Request, build_opener

from ..federal.senate_transport import NoRedirect
from .ac_queue import draw
from .inventory import atomic, origin, save
from .robots import Policy
from .transport import STATE_USER_AGENT

ORIGIN = origin("ac")
DATA = Path.home() / "_data/librejustice"
DAY = 86400
MAX_BYTES = 128 * 1024 * 1024


def digest(data):
    return sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def source_url(row):
    link = row.get("texto_integral")
    if not isinstance(link, str) or not link:
        return None
    parts = urlsplit(link)
    prefix = f"/media/sapl/public/normajuridica/{row['ano']}/{row['id']}/"
    name = unquote(parts.path.removeprefix(prefix))
    if (parts.scheme not in ("http", "https") or parts.netloc != urlsplit(ORIGIN).netloc
            or not parts.path.startswith(prefix) or not name or name in (".", "..")
            or "/" in name or "\\" in name or parts.query or parts.fragment):
        return None
    return parts._replace(scheme="https").geturl()


@contextmanager
def locked(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


class Host:
    def __init__(self, state, opener=None, *, evidence=None):
        self.state = state
        self.evidence = evidence or state
        self.open = opener or build_opener(NoRedirect()).open
        self.interval = 60
        self.clock_path = state / "clock.json"
        self.pending = state / "in-flight.json"

    def stop(self, url, reason):
        save(self.state / "DENIED.json", {"url": url, "reason": reason, "at": time.time()})
        raise PermissionError(f"{reason}: {url}")

    def available(self):
        for base in (self.state, self.evidence):
            if (base / "DENIED.json").exists():
                raise PermissionError(f"publisher stop recorded in {base}/DENIED.json")
        if self.pending.exists():
            attempt = load(self.pending)
            path = self.evidence / "responses" / (digest(attempt["url"].encode()) + ".json")
            receipt = load(path) if path.exists() else {}
            if any(receipt.get(k) != attempt[k] for k in ("url", "started")):
                raise RuntimeError(f"unresolved attempt: inspect {self.pending} before restart")
            response_bytes(self.evidence, receipt, attempt["url"])
            # The atomic response commit proves that the server finished. A crash
            # between that commit and the clock update must not reset the delay.
            prior = load(self.clock_path) if self.clock_path.exists() else {}
            save(self.clock_path, dict(finished=receipt["finished"], interval=max(
                60, attempt.get("interval", 60), prior.get("interval", 60))))
            self.pending.unlink()

    def request(self, url, *, max_bytes=MAX_BYTES):
        self.available()
        if urlsplit(url)[:2] != urlsplit(ORIGIN)[:2]:
            raise ValueError("outside approved host")
        clocks = [load(p) for p in (self.clock_path, self.evidence / "host-bootstrap.json")
                  if p.exists()]
        deadline = time.time() + 60 if not clocks else 0
        for entry in clocks:
            finished, interval = entry["finished"], entry["interval"]
            if not all(math.isfinite(v) for v in (finished, interval)) or interval < 60:
                raise ValueError("invalid persistent host clock")
            deadline = max(deadline, finished + max(self.interval, interval))
        time.sleep(max(0, deadline - time.time()))
        started = time.time()
        save(self.pending, dict(url=url, started=started, interval=self.interval))
        try:
            try:
                response = self.open(Request(url, headers={"User-Agent": STATE_USER_AGENT}), timeout=90)
            except HTTPError as exc:
                response = exc
            with response:
                code = response.status
                kind = response.headers.get("Content-Type", "")
                # Never follow redirects automatically. Never retry a refusal.
                if code not in (200, 404, 410):
                    self.stop(url, f"HTTP {code}")
                raw = response.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    raise ValueError(f"response exceeds {max_bytes} bytes")
                declared = response.headers.get("Content-Length")
                if declared and int(declared) != len(raw):
                    raise ValueError("truncated response")
            finished = time.time()
            receipt = dict(url=url, started=started, finished=finished, http_status=code,
                           bytes=len(raw), sha256=digest(raw), content_type=kind,
                           fetched_at=datetime.fromtimestamp(finished, timezone.utc).isoformat())
            path = self.evidence / "blobs" / receipt["sha256"]
            if not path.exists():
                atomic(path, raw)
            # A committed URL-bound response lets restart finish a row without a second GET.
            save(self.evidence / "responses" / (digest(url.encode()) + ".json"), receipt)
            return receipt, raw
        finally:
            finished = time.time()
            save(self.clock_path, dict(finished=finished, interval=self.interval))
            with (self.evidence / "requests.jsonl").open("a") as log:
                log.write(json.dumps(dict(url=url, started=started, finished=finished,
                                          http_status=locals().get("code"))) + "\n")
            self.pending.unlink(missing_ok=True)


class Page(HTMLParser):
    """Stable visible policy surface (skip scripts, style, CSRF values and layout)."""
    def __init__(self):
        super().__init__()
        self.skip = False
        self.fragments = []
        self.links = []
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style"):
            self.skip = True
        if tag == "a":
            self.anchor = (attrs.get("href", ""), [])

    def handle_data(self, data):
        if not self.skip:
            text = " ".join(data.split())
            if text:
                self.fragments.append(text)
                if self.anchor:
                    self.anchor[1].append(text)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = False
        if tag == "a" and self.anchor:
            href, label = self.anchor
            if href and re.search(r"termos?|licen[çcs]|condi[çc][õo]es|terms.of.use|"
                                  r"pol[ií]tica|creativecommons|direitos autorais",
                                  href + " " + " ".join(label), re.I):
                self.links.append((href, " ".join(label)))
            self.anchor = None


def recent(ts):
    return 0 <= time.time() - ts < DAY


def response_bytes(root, receipt, url):
    fingerprint = receipt["sha256"]
    if (receipt["url"] != url or receipt["http_status"] not in (200, 404, 410)
            or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
            or not math.isfinite(receipt["started"]) or not math.isfinite(receipt["finished"])
            or receipt["finished"] < receipt["started"]):
        raise ValueError("invalid cached response")
    raw = (root / "blobs" / fingerprint).read_bytes()
    if digest(raw) != fingerprint or len(raw) != receipt["bytes"]:
        raise ValueError("cached bytes mismatch")
    return raw


def cached(host, url, *, policy=False):
    path = host.evidence / "responses" / (digest(url.encode()) + ".json")
    if path.exists():
        receipt = load(path)
        if receipt["url"] != url:
            raise ValueError("cached URL mismatch")
        if not policy or recent(receipt["finished"]):
            return receipt, response_bytes(host.evidence, receipt, url)
    return host.request(url, max_bytes=4*1024*1024 if policy else MAX_BYTES)


def policy(host):
    directory = host.evidence / "policy"
    directory.mkdir(exist_ok=True)
    bootstrap = load(directory / "bootstrap.json") if (directory / "bootstrap.json").exists() else {}

    def read(url, filename, prefix):
        when = bootstrap.get(prefix + "_finished_at", 0)
        if bootstrap.get(prefix + "_url") == url and recent(when):
            raw = (directory / filename).read_bytes()
            return raw, when
        receipt, raw = cached(host, url, policy=True)
        if receipt["http_status"] != 200:
            host.stop(url, "publisher policy unavailable")
        atomic(directory / filename, raw)
        return raw, receipt["finished"]

    robot_bytes, checked = read(ORIGIN + "/robots.txt", "robots.txt", "robots")
    rules = Policy(robot_bytes.decode("utf-8-sig"))
    host.interval = max(60, rules.interval)
    if host.clock_path.exists():
        clock = load(host.clock_path)
        clock["interval"] = host.interval
        save(host.clock_path, clock)

    def permitted(url):
        if not rules.permits(url):
            host.stop(url, "robots disallows request")

    home = bootstrap.get("home_url", ORIGIN + "/")
    if urlsplit(home)[:2] != urlsplit(ORIGIN)[:2]:
        raise ValueError("invalid homepage origin")
    permitted(home)
    html, _ = read(home, "home.html", "home")
    page = Page()
    page.feed(html.decode("utf-8-sig"))
    if not page.fragments or not re.search(rb"<html\b|<!doctype html", html, re.I):
        host.stop(home, "unexpected homepage response")
    links = {}
    for href, label in page.links:
        target = urljoin(home, href)
        if target in links:
            continue
        item = dict(label=label)
        if target != home and urlsplit(target)[:2] == urlsplit(ORIGIN)[:2]:
            permitted(target)
            receipt, raw = cached(host, target, policy=True)
            if receipt["http_status"] != 200:
                host.stop(target, "linked terms unavailable")
            item["sha256"] = digest(raw)
        links[target] = item
    bundle = dict(robots_sha256=digest(robot_bytes), home_text=page.fragments, links=links)
    stable_text = [re.sub(r"^Informações foram atualizadas em \d{2}/\d{2}/\d{4}$",
                          "Informações foram atualizadas em [data]", text)
                   for text in page.fragments]
    fingerprint = digest(json.dumps(dict(bundle, home_text=stable_text), ensure_ascii=False,
                                    sort_keys=True).encode())
    save(directory / "current.json", dict(sha256=fingerprint, checked_at=checked,
                                          home_sha256=digest(html), **bundle))
    return rules, checked, fingerprint


def read_queue(root):
    expected, binding = draw()
    raw = (root / "queue.json").read_bytes()
    if raw != expected or binding != load(root / "draw.json"):
        raise ValueError("queue or Q2 draw differs from the complete Acre freeze")
    return json.loads(raw)


def pending_rows(root, queue):
    pending = []
    for entry in queue:
        row = entry["row"]
        path = root / "receipts" / f"{row['id']}.json"
        if not path.exists():
            pending.append(row)
            continue
        url = source_url(row)
        expected = dict(id=row["id"], url=url)
        if url is None:
            expected["status"] = "unsupported_url" if row.get("texto_integral") else "missing_url"
        else:
            response = load(root / "responses" / (digest(url.encode()) + ".json"))
            response_bytes(root, response, url)
            expected.update(response, status="captured" if response["http_status"] == 200 else "not_found")
        if load(path) != expected:
            raise ValueError(f"row {row['id']} receipt differs from source response")
    return pending


def acquire(root, limit, *, policy_only=False, approve=None):
    queue = read_queue(root)
    state = DATA / "ac-tier-a" / "host"
    with locked(state / "worker.lock"):
        host = Host(state, evidence=root)
        host.available()
        pending = pending_rows(root, queue)
        if not pending and not policy_only and not approve:
            return
        rules, checked, fingerprint = policy(host)
        approval = root / "policy" / "approved.json"
        if approve:
            if approve != fingerprint:
                raise ValueError("review fingerprint differs from current policy")
            save(approval, dict(sha256=approve, at=time.time()))
            return
        if policy_only:
            print(fingerprint, flush=True)
            return
        for row in pending[:limit]:
            if not recent(checked):
                rules, checked, fingerprint = policy(host)
            if not approval.exists() or load(approval)["sha256"] != fingerprint:
                raise PermissionError(f"review policy/current.json and approve {fingerprint}")
            url = source_url(row)
            record = dict(id=row["id"], url=url, status="missing_url")
            if url is None and row.get("texto_integral"):
                record["status"] = "unsupported_url"
            elif url is not None:
                if not rules.permits(url):
                    host.stop(url, "robots disallows request")
                receipt, raw = cached(host, url)
                if receipt["http_status"] == 200 and (
                    "text/html" in receipt["content_type"].lower()
                    or re.match(rb"\s*(?:<!doctype html|<html\b)", raw[:512], re.I)
                ):
                    host.stop(url, "unexpected HTML for source file; inspect cached response")
                record.update(receipt, status="captured" if receipt["http_status"] == 200 else "not_found")
            save(root / "receipts" / f"{row['id']}.json", record)
            print(json.dumps(record, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=20, help="maximum new inventory rows")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--policy-only", action="store_true")
    mode.add_argument("--approve-policy", metavar="SHA256")
    args = parser.parse_args()
    if not 1 <= args.limit <= 2366:
        parser.error("limit must be between 1 and 2366")
    root = args.root.resolve()
    if not root.is_relative_to(DATA.resolve() / "ac-tier-a"):
        parser.error("generation must be under ~/_data/librejustice/ac-tier-a")
    acquire(root, args.limit, policy_only=args.policy_only, approve=args.approve_policy)


if __name__ == "__main__":
    main()
