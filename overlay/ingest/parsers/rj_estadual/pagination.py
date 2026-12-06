"""Freeze ALERJ's publisher-linked ordinary-law pages and reconcile their overlapping IDs."""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from overlay.ingest.core.publisher_archive import observe
from overlay.ingest.core.publisher_http import PublisherClient
from overlay.ingest.parsers.rj_estadual.inventory import parse_page
from overlay.ingest.parsers.rj_estadual.status import evidence, verified

ORIGIN = "https://www3.alerj.rj.gov.br"
FIRST = "/CONTLEI.NSF/LeiOrdInt?OpenForm&Count=15&ResortAscending=0"


def wrapper(target):
    return ORIGIN + "/lotus_notes/default.asp?" + urlencode(
        {"id": 2, "url": base64.b64encode(target.encode("ascii")).decode("ascii")})


def enumerate_pages(root, limit=None, client=None):
    if limit is not None and limit < 1:
        raise ValueError("page limit must be positive")
    start = 1
    target = FIRST
    records = {}
    statuses = {}
    pages = []
    overlap = 0
    while True:
        key = str(start)
        rows, following = observe(root, key, wrapper(target), None, lambda b: parse_page(b, start), client)
        shared = records.keys() & rows.keys()
        if not rows.keys() - records.keys() or any(records[i] != rows[i] for i in shared):
            raise ValueError("unstable or repeated ALERJ pagination")
        overlap += len(shared)
        receipt = json.loads((Path(root) / "receipts" / (key + ".json")).read_bytes())
        for act, row in rows.items():
            label = row["publisher_status"]
            valid_identity = row["year"] is not None and row["number"].isdigit() and int(row["number"]) > 0
            summary = row["summary"] or ""
            absent = summary.casefold().rstrip(".") == "obs. esta lei não consta em nenhum arquivo"
            statuses[act] = {
                "status": verified(label) if valid_identity and not absent else "unknown",
                "evidence": evidence(receipt, "Ementa", summary) if absent else evidence(receipt, "Status", label),
                "retrieved_at": receipt["fetched_at"],
                **({} if valid_identity else {"reason": "missing numbered and dated law identity"}),
            }
        records.update(rows)
        pages.append(start)
        if not following:
            start = None
            break
        next_start = int(parse_qs(urlsplit(following).query)["Start"][0])
        if next_start <= start:
            raise ValueError("ALERJ pagination did not advance")
        start, target = next_start, following
        if len(pages) == limit:
            break
    return {"complete": start is None, "next_start": start, "pages": pages, "count": len(records),
            "overlapping_rows": overlap, "counts_by_year": dict(sorted(Counter(
                str(row["year"] or "unknown") for row in records.values()).items())),
            "records": records, "statuses": statuses}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("--pages", type=int)
    cli.add_argument("--offline", action="store_true")
    args = cli.parse_args()
    result = enumerate_pages(args.archive, args.pages, None if args.offline else PublisherClient(ORIGIN))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
