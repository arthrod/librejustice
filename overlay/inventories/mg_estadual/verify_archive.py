"""Reconcile the SEF fiscal directory with frozen HTTP responses, offline."""
import csv
from collections import Counter
from html import unescape
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit

from overlay.ingest.core.publisher_archive import observe

DIRECTORY = Path(__file__).resolve().parent
ORIGIN = "https://www.fazenda.mg.gov.br"


def verify():
    totals = Counter()
    expected = set()
    archive = DIRECTORY / "chronological"
    with (DIRECTORY / "acts.csv").open() as source:
        for row in csv.DictReader(source):
            href = row["first_href"]
            if row["labelled_federal"] == "True":
                totals["labelled federal"] += 1
            elif not href:
                totals["unlinked"] += 1
            elif urlsplit(urljoin(ORIGIN, href)).netloc != urlsplit(ORIGIN).netloc:
                totals["external publisher"] += 1
            elif row["year"] == "2024":
                totals["separate annual import"] += 1
            else:
                key = f"{row['year']}-{row['number']}"
                expected.add(key)
                raw = observe(archive, key, urljoin(ORIGIN, href), None, bytes)
                title = re.search(rb"<title\b[^>]*>(.*?)</title>", raw, re.I | re.S)
                if not title:
                    raise ValueError(f"Missing HTML title for {key}")
                title_numbers = re.findall(r"\d+(?:\.\d{3})*", unescape(title[1].decode("latin1")))
                if row["number"] not in [n.replace(".", "") for n in title_numbers]:
                    print(f"{key}: title requires body-level identity review")
                totals["archived response"] += 1
    if expected != {p.stem for p in (archive / "receipts").glob("*.json")}:
        raise ValueError("Receipt identities differ from the fiscal directory")
    return totals


if __name__ == "__main__":
    for category, count in sorted(verify().items()):
        print(f"{category}: {count}")
