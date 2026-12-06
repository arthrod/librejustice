"""Acquire linked LegIn editions serially or replay the same discovery graph offline."""

import argparse
from collections import deque
from contextlib import ExitStack
import fcntl
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from zipfile import Path as ZipPath, ZipFile

from . import camara_gate, camara_publication, senate_acquisition
from .camara_scanner import matched_rows
from .camara_transport import Capture, TruncatedTransfer, read_blob, replay_get
from .legin_crosscheck import DATA


def walk(row, get, receipts):
    errors = []
    editions = []
    assets = {}

    def fetch(url):
        try:
            return get(url)
        except TruncatedTransfer as exc:
            errors.append(dict(url=url, reason=str(exc), capture=receipts[url]))
        except HTTPError as exc:
            if exc.code not in (404, 410):
                raise
            exc.close()
            errors.append(dict(url=url, reason=f"http_{exc.code}", capture=receipts[url]))
        return None

    url = row["detail_url"]
    raw = fetch(url)
    if raw is None:
        return camara_gate.assess(row, [], errors=errors)
    try:
        candidates = camara_publication.discover(raw, url)
    except ValueError as exc:
        result = camara_gate.assess(row, [], errors=[dict(url=url, reason=str(exc))])
        result["detail_capture"] = receipts[url]
        return result

    catalog_assets = {item["url"] for item in candidates if item["role"] == "annex"}
    supplemental = {item["url"] for item in candidates if item["role"] == "republication_annex"}
    pending = deque(item for item in candidates if item["role"] in {"original", "compiled"})
    visited = set()
    while pending:
        candidate = pending.popleft()
        link = candidate["url"]
        if link in visited:
            continue
        visited.add(link)
        raw = fetch(link)
        if raw is None:
            continue
        try:
            discovered = camara_publication.discover(raw, link)
        except ValueError as exc:
            errors.append(dict(url=link, role=candidate["role"], reason=str(exc), capture=receipts[link]))
            continue
        pending.extend(item for item in discovered if item["role"] in {"original", "compiled"})
        supplemental.update(item["url"] for item in discovered if item["role"] == "republication_annex")
        annexes = catalog_assets | {item["url"] for item in discovered if item["role"] == "annex"}
        editions.append(dict(**candidate, raw=raw, fetched_at=receipts[link]["fetched_at"],
                             annex_urls=sorted(annexes)))
    for link in sorted(catalog_assets.union(supplemental, *(v["annex_urls"] for v in editions))):
        if fetch(link) is not None:
            assets[link] = receipts[link]
    result = camara_gate.assess(row, editions, errors=errors, annex_captures=assets)
    result["detail_capture"] = receipts[url]
    result["annex_captures"] = assets
    result["republication_annex_urls"] = sorted(supplemental)
    return result


def run(source, output, live=False):
    roster = matched_rows()
    with ExitStack() as resources, TemporaryDirectory() as temporary:
        if live:
            source.mkdir(parents=True, exist_ok=True)
            lock = resources.enter_context((source / ".capture.lock").open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX)
            client = Capture(source)
            client.preflight()
            get, receipts = client.get, client.rows
        else:
            blobs = ZipPath(resources.enter_context(ZipFile(source))) if source.is_file() else source
            receipts = json.loads((blobs / "receipts.json").read_bytes())
            for url in receipts:
                read_blob(blobs, receipts, url)

            def get(url):
                return replay_get(blobs, receipts, url)

        records = [walk(row, get, receipts) for row in roster]
        baseline = Path(temporary)
        replayed = senate_acquisition.replay(baseline, [])
        expected = json.loads((senate_acquisition.DATA / "acquisition-summary.json").read_bytes())
        if replayed["ledger_sha256"] != expected["ledger_sha256"]:
            raise ValueError("baseline ledger differs from the frozen F1 acquisition")
        return camara_gate.write_results(output, records, roster, baseline)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source", type=Path, default=DATA / "camara/publication-captures.zip")
    parser.add_argument("--live", action="store_true", help="acquire into a cache directory")
    args = parser.parse_args()
    run(args.source, args.output, args.live)
