"""Rebuild SEF/MG's chronological directory from the frozen publisher HTML."""

import csv
import gzip
import hashlib
import re
import sys
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[3]
CAPTURE = ROOT / "overlay/fixtures/raw/mg_estadual/sef_chronological_index.html.gz"
CITATION = re.compile(
    r"Lei n[º°] (\d{1,2}\.\d{3}),?[ -]+(?:de )?(\d{1,2})º?/(\d{1,2})/(\d{4}|\d{2})\b",
    re.IGNORECASE,
)


class IndexCells(HTMLParser):
    """The publisher uses one table cell per citation, including an unlinked law."""

    def __init__(self):
        super().__init__()
        self.cells = []
        self.parts = None
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "td":
            self.parts = []
            self.links = []
        elif tag == "a" and self.parts is not None:
            self.links.append(dict(attrs).get("href") or "")

    def handle_data(self, data):
        if self.parts is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "td" and self.parts is not None:
            self.cells.append((" ".join("".join(self.parts).split()), self.links))
            self.parts = None


def link_identity(href):
    parts = urlsplit(href)
    if not parts.netloc:
        match = re.fullmatch(r"/empresas/legislacao_tributaria/leis/(?:(\d{4})/)?l(\d+)_(\d{4})\.html", parts.path)
        if match and (match[1] is None or match[1] == match[3]):
            return int(match[2]), int(match[3])
    if parts.hostname == "hera.almg.gov.br":
        params = parse_qs(parts.query)
        if "s2" in params and "s3" in params:
            return int(params["s2"][0]), int(params["s3"][0])
        match = re.fullmatch(r"LEI (\d+) (\d{4})\.NORM\.", params["s1"][0])
        if match:
            return int(match[1]), int(match[2])
    raise ValueError(f"Unrecognized publisher link: {href}")


def directory_rows():
    source = gzip.decompress(CAPTURE.read_bytes())
    if hashlib.sha256(source).hexdigest() != "bbd3e3d0c22a2d35dfbaff4288392127978da5994bd333a2390291b7062d43b2":
        raise ValueError("Chronological index differs from the frozen capture")
    parser = IndexCells()
    parser.feed(source.decode("cp1252"))
    records = {}
    for text, links in parser.cells:
        match = CITATION.match(text)
        if match is None:
            raise ValueError(f"Unrecognized directory entry: {text}")
        number, day, month, year = match.groups()
        number = int(number.replace(".", ""))
        href = links[0] if links else ""
        if href:
            linked_number, linked_year = link_identity(href)
            if number != linked_number or not str(linked_year).endswith(year):
                raise ValueError(f"Publisher link disagrees with citation: {text}")
            year = linked_year
        elif len(year) != 4:
            raise ValueError(f"Unresolved century: {text}")
        enacted = date(int(year), int(month), int(day))
        federal = "(lei federal)" in text.lower()
        key = enacted.year, number
        fields = ("lei", number, enacted.year, enacted.isoformat(), federal, href)
        if key in records and records[key][0] != fields:
            raise ValueError(f"Conflicting directory entries: {key}")
        count = records[key][1] + 1 if key in records else 1
        records[key] = fields, count
    return [(*fields, count) for fields, count in sorted(records.values(), key=lambda item: (item[0][2], item[0][1]))]


def replay():
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("type", "number", "year", "date", "labelled_federal", "first_href", "index_rows"))
    writer.writerows(directory_rows())


if __name__ == "__main__":
    replay()
