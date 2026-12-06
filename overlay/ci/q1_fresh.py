"""Archive and replay independent ALESP Q1 text requests."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import fcntl
from http.client import IncompleteRead
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from urllib.robotparser import RobotFileParser

from overlay.ingest.parsers.federal.senate_inventory import atomic, encoded
from overlay.ingest.parsers.federal.senate_transport import NoRedirect

ORIGIN = "https://www.al.sp.gov.br"
AGENT = "JusticaLivre"
UA = AGENT + "/1.0 (+https://github.com/arthrod/librejustice/issues)"
BLOCK = {401, 403, 429}


class Archive:
    def __init__(self, root):
        self.root = root

    def receipt_path(self, key):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            raise ValueError(f"invalid receipt key: {key!r}")
        return self.root / "receipts" / (key + ".json")

    def save(self, key, url, status, headers, body):
        previous = self.read(key, url)
        if previous:
            ref, stored = previous
            if ref["http_status"] != status or stored != body:
                raise ValueError(f"conflicting capture for {key}")
            return ref
        digest = sha256(body).hexdigest()
        receipt = dict(url=url, http_status=status, headers=dict(headers), sha256=digest,
                       retrieved_at=datetime.now(timezone.utc).isoformat(), user_agent=UA)
        atomic(self.root / "blobs" / digest, body)
        atomic(self.receipt_path(key), encoded(receipt))
        return receipt

    def read(self, key, url):
        receipt = self.receipt_path(key)
        if not receipt.exists():
            return None
        ref = json.loads(receipt.read_bytes())
        if ref["url"] != url or not re.fullmatch("[0-9a-f]{64}", ref["sha256"]):
            raise ValueError(f"invalid capture for {key}")
        body = (self.root / "blobs" / ref["sha256"]).read_bytes()
        if sha256(body).hexdigest() != ref["sha256"]:
            raise ValueError(f"damaged capture for {key}")
        return ref, body


class Publisher:
    def __init__(self, archive, host_state=None):
        self.archive = archive
        self.policy = None
        self.interval = 2
        self.open = build_opener(NoRedirect()).open
        self.stop = archive.root / "publisher-stop.json"
        self.host = host_state or (Path.home() / ".cache/librejustice/q1/www.al.sp.gov.br")

    def halt(self, reason):
        # Save the shared stop before reading a response body that may be interrupted.
        reason = dict(reason, stopped_at=datetime.now(timezone.utc).isoformat())
        atomic(self.host / "publisher-stop.json", encoded(reason))
        atomic(self.stop, encoded(reason))

    def defer_until(self, timestamp):
        atomic(self.host / "next-request", str(timestamp).encode())

    def request(self, key, url):
        # Caller holds the host lock, including while a response is in flight.
        deadline = self.host / "next-request"
        last = self.archive.root / "last-request"
        earliest = float(deadline.read_text()) if deadline.exists() else 0
        if last.exists():
            earliest = max(earliest, float(last.read_text()) + self.interval)
        delay = earliest - time.time()
        if delay > 0:
            time.sleep(delay)
        started = time.time()
        self.defer_until(started + self.interval)
        atomic(last, str(started).encode())
        try:
            response = self.open(Request(url, headers={"User-Agent": UA}), timeout=45)
        except HTTPError as exc:
            response = exc
        with response:
            retry_after = response.headers.get("Retry-After")
            if response.status in BLOCK or retry_after is not None:
                self.halt(dict(url=url, http_status=response.status, retry_after=retry_after))
                if retry_after:
                    try:
                        until = (time.time() + int(retry_after) if retry_after.isdecimal()
                                 else parsedate_to_datetime(retry_after).timestamp())
                        self.defer_until(max(started + self.interval, until))
                    except (OverflowError, ValueError, TypeError):
                        pass  # An unusable Retry-After still leaves the host stopped.
            try:
                body = response.read()
            except IncompleteRead as exc:
                raise OSError(f"incomplete response from {url}") from exc
            ref = self.archive.save(key, url, response.status, response.headers, body)
        return ref, body

    def get(self, key, url):
        parsed = urlsplit(url)
        if (parsed.scheme, parsed.netloc) != ("https", "www.al.sp.gov.br"):
            return None, "outside_reviewed_origin"
        self.host.mkdir(parents=True, exist_ok=True)
        with (self.host / "host.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            shared_stop = self.host / "publisher-stop.json"
            if shared_stop.exists():
                atomic(self.stop, shared_stop.read_bytes())
            if self.stop.exists():
                return None, "publisher_stop"
            if self.policy is None:
                key_robots = "robots-" + str(time.time_ns())
                ref, data = self.request(key_robots, ORIGIN + "/robots.txt")
                if self.stop.exists():
                    return None, "publisher_stop"
                if ref["http_status"] != 200 or not re.search(
                    rb"(?im)^\s*user-agent\s*:", data.removeprefix(b"\xef\xbb\xbf")
                ):
                    self.halt(dict(reason="robots_unavailable", receipt=key_robots, url=ref["url"]))
                    return None, "robots_unavailable"
                self.policy = RobotFileParser()
                self.policy.parse(data.decode("utf-8-sig", errors="replace").splitlines())
                rate = self.policy.request_rate(AGENT)
                self.interval = max(self.interval, self.policy.crawl_delay(AGENT) or 0,
                                    rate.seconds / rate.requests if rate and rate.requests else 0)
                started = float((self.archive.root / "last-request").read_text())
                self.defer_until(started + self.interval)
            if not self.policy.can_fetch(AGENT, url):
                return None, "robots_disallow"
            return self.request(key, url), None


def target(row):
    doc = row.get("record") or {}
    if doc.get("availability") == "metadata_only":
        body_url = (doc.get("official_body_capture") or {}).get("url")
        if body_url:
            return body_url
    return doc.get("source_url") or row.get("inventory_url")


def receipt_key(row):
    if target(row) != (row.get("record") or {}).get("source_url"):
        return row["id_norma"] + "-body"
    return row["id_norma"]


def collect(rows, archive, client):
    root = archive.root
    # Interleave tiers so an interruption has a visible denominator in each tier.
    groups = defaultdict(list)
    for row in rows:
        groups[row["tier"]].append(row)
    ordered = (row for batch in zip_longest(*groups.values()) for row in batch if row)
    for row in ordered:
        key, url = receipt_key(row), target(row)
        if not url or archive.read(key, url):
            continue
        try:
            _, reason = client.get(key, url)
            if reason:
                atomic(root / "skipped" / (key + ".json"), encoded(dict(url=url, reason=reason)))
        except (URLError, TimeoutError, OSError) as exc:
            atomic(root / "transport-error.json", encoded(dict(url=url, error=str(exc))))
            break
        if client.stop.exists():
            break



def run(rows, root, fetch, catalogue=None):
    archive = Archive(root)
    client = Publisher(archive)
    if fetch:
        collect(rows, archive, client)
    from overlay.ci.q1_compare_text import compare_body
    output = []
    for row in rows:
        key, url = row["id_norma"], target(row)
        item = {k: row[k] for k in ("id_norma", "tier", "decade", "id_tipo")}
        item["url"] = url
        stored = archive.read(receipt_key(row), url) if url else None
        if stored:
            ref, body = stored
            item["capture"] = {k: ref[k] for k in ("url", "sha256", "retrieved_at", "http_status")}
            if ref["http_status"] == 200:
                headers = {k.lower(): v for k, v in ref["headers"].items()}
                detail = compare_body(
                    row["record"], body, url=url, content_type=headers.get("content-type", ""),
                    catalogue=(catalogue or {}).get(key),
                )
                fresh = detail.pop("fresh_text", None)
                if fresh:
                    atomic(root / "texts" / (key + ".txt"), fresh.encode())
                alternate = detail.pop("alternate_text", None)
                if alternate:
                    atomic(root / "texts" / (key + ".alternate.txt"), alternate.encode())
                item.update(detail)
            else:
                item.update(status="missing_fresh_text", reason=f"http_{ref['http_status']}")
        else:
            reason = "unattempted"
            if not url:
                reason = "missing_source_url"
            elif urlsplit(url).netloc == "www.imprensaoficial.com.br":
                reason = "publisher_terms_individual_access"
            elif urlsplit(url).netloc != "www.al.sp.gov.br":
                reason = "outside_reviewed_origin"
            elif (skip := root / "skipped" / (receipt_key(row) + ".json")).exists():
                skipped = json.loads(skip.read_bytes())
                if skipped["url"] != url:
                    raise ValueError(f"skip receipt URL mismatch for {key}")
                reason = skipped["reason"]
            elif client.stop.exists():
                reason = "publisher_stop"
            elif client.policy and not client.policy.can_fetch(AGENT, url):
                reason = "robots_disallow"
            item.update(status="missing_fresh_text", reason=reason)
        doc = row["record"] or {}
        item["frozen_text_present"] = doc.get("availability") == "full_text" and bool((doc.get("text") or "").strip())
        item["frozen_source_sha256"] = (doc.get("capture") or {}).get("sha256")
        item["frozen_acquisition_status"] = doc.get("acquisition_status")
        item["fresh_text_present"] = bool(item.get("fresh_normalized_sha256"))
        output.append(item)
    atomic(root / "results.jsonl", b"".join(map(encoded, output)))
    summary = {}
    for tier in sorted({r["tier"] for r in rows}):
        selected = [row for row in output if row["tier"] == tier]
        counts = Counter(row["status"] for row in selected)
        sides = Counter((r["frozen_text_present"], r["fresh_text_present"]) for r in selected)
        compared = counts["match"] + counts["mismatch"]
        summary[tier] = dict(selected=counts.total(), statuses=counts, compared=compared,
                             comparison_views=Counter(
                                 r.get("comparison_view", "unmarked") for r in selected
                                 if r["status"] in ("match", "mismatch")),
                             missing_frozen_only=sides[False, True],
                             missing_fresh_only=sides[True, False], missing_both=sides[False, False],
                             mismatch_fraction=counts["mismatch"] / compared if compared else None,
                             passed=compared == counts.total() and counts["mismatch"] < compared / 100)
    atomic(root / "summary.json", encoded(summary))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true", help="request missing receipts after terms review")
    args = parser.parse_args()
    from overlay.ci.alesp_sample import comparison_catalogue, frozen_sample
    args.archive.mkdir(parents=True, exist_ok=True)
    with (args.archive / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rows = frozen_sample(args.snapshot)
        identity = sha256(b"".join(map(encoded, rows))).hexdigest().encode()
        marker = args.archive / "cohort.sha256"
        if marker.exists() and marker.read_bytes() != identity:
            raise ValueError("archive belongs to a different frozen cohort")
        atomic(marker, identity)
        atomic(args.archive / "sample.jsonl", b"".join(map(encoded, rows)))
        catalogue = comparison_catalogue(row["id_norma"] for row in rows)
        run(rows, args.archive, args.fetch, catalogue)


if __name__ == "__main__":
    main()
