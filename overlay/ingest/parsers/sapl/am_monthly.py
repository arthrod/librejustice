"""Locate SAPL ordinary laws in archived monthly Legisla.AM listings."""
import argparse
from collections import defaultdict
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

from ..state_act_capture import plain
from .replay import replay_inventory


ORIGIN = "https://legisla.imprensaoficial.am.gov.br"
MONTHS = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()
TITLE = re.compile(r"LEI\s+N[.\sº°]*([\d.]+(?:-[A-Z]+)?),?\s+DE\s+(\d{1,2})\s+DE\s+(\w+)\s+DE\s+(\d{4})\.?", re.I)


def matches(listing, receipt, inventory):
    digest = sha256(listing).hexdigest()
    if digest != receipt["sha256"]:
        raise ValueError("Legisla.AM monthly listing digest mismatch")
    month = re.fullmatch(re.escape(ORIGIN) + r"(/diario_am/12/\d{4}/(?:[1-9]|1[0-2]))(?:\?page=[1-9]\d*)?", receipt["url"])
    html = listing.decode()
    if not month or not html.rstrip().lower().endswith("</html>"):
        raise ValueError("unexpected Legisla.AM monthly page")
    rows = defaultdict(list)
    for entry in inventory:
        row = entry.row
        if row["tipo"] == 1:
            rows[(str(row["numero"]).replace(".", "").upper(), row["data"])].append(entry)
    results = []
    for block in re.findall(r'<li class="item-li">(.*?)</li>', html, re.S):
        title = re.search(r"<h5>(.*?)</h5>", block, re.S)
        parsed = TITLE.fullmatch(plain(title[1])) if title else None
        if not parsed or parsed[3].lower() not in MONTHS:
            continue
        number = parsed[1].replace(".", "").upper()
        signed = date(int(parsed[4]), MONTHS.index(parsed[3].lower()) + 1, int(parsed[2])).isoformat()
        links = set(re.findall(r'href="(' + re.escape(month[1]) + r'/[1-9]\d*)"', block))
        if len(links) != 1:
            continue
        for entry in rows[number, signed]:
            results.append(dict(sapl_id=entry.row["id"], number=number, date=signed,
                                sapl_page_sha256=entry.page_sha256, listing_sha256=digest,
                                listing_url=receipt["url"], edition_url=ORIGIN + next(iter(links))))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sapl_inventory", type=Path)
    parser.add_argument("listings", nargs="+", type=Path, help="HTML pages with adjacent JSON receipts")
    args = parser.parse_args()
    _, inventory = replay_inventory("am", args.sapl_inventory)
    for path in args.listings:
        for candidate in matches(path.read_bytes(), json.loads(path.with_suffix(".json").read_bytes()), inventory):
            print(json.dumps(candidate, ensure_ascii=False))
