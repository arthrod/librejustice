"""Freeze ALERJ law responses linked by one or more captured ordinary-law listings."""
import argparse
import gzip
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from overlay.ingest.core.publisher_archive import observe
from overlay.ingest.core.publisher_http import PublisherClient
from overlay.ingest.parsers.rj_estadual.inventory import DOC, Listing

ORIGIN = "https://alerjln1.alerj.rj.gov.br"


class Links(Listing):
    def __init__(self):
        super().__init__()
        self.links = {}

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        target = dict(attrs).get("data-role", "")
        if tag == "a" and (match := DOC.fullmatch(target)):
            self.links[match[1].lower()] = ORIGIN + target


def freeze(listings, root, client):
    root = Path(root)
    planned = {}
    for listing in listings:
        data = Path(listing).read_bytes()
        page = (gzip.decompress(data) if data.startswith(b"\x1f\x8b") else data).decode()
        if not page.rstrip().lower().endswith("</html>"):
            raise ValueError("incomplete ALERJ listing")
        parser = Links()
        parser.feed(page)
        parser.close()
        if not parser.records or parser.records.keys() != parser.links.keys():
            raise ValueError("incomplete ALERJ links")
        for key, record in parser.records.items():
            entry = {"url": parser.links[key], "number": record["number"], "year": record["year"]}
            if key in planned and planned[key] != entry:
                raise ValueError("conflicting ALERJ records across pages")
            planned[key] = entry
    root.mkdir(exist_ok=True, parents=True)
    index = root / "index.json"
    if index.exists() and json.loads(index.read_bytes()) != planned:
        raise ValueError("use a new capture directory for a changed inventory")
    with NamedTemporaryFile(dir=root, delete=False, mode="w") as temp:
        json.dump(planned, temp, ensure_ascii=False, indent=2)
        temp.write("\n")
    Path(temp.name).replace(index)
    for key, entry in planned.items():
        observe(root, key, entry["url"], None, validate_act, client)


def validate_act(body):
    page = body.decode("cp1252")
    if "<title>Lei Ordinária</title>" not in page or not page.rstrip().lower().endswith("</html>"):
        raise ValueError("unexpected ALERJ response")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("listings", nargs="+", type=Path)
    cli.add_argument("--offline", action="store_true")
    args = cli.parse_args()
    freeze(args.listings, args.output, None if args.offline else PublisherClient(ORIGIN))
