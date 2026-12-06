"""Freeze ALERJ law responses linked by one or more captured ordinary-law listings."""
import argparse
import gzip
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from overlay.ingest.parsers.state_act_capture import plain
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
        def verify(body):
            return validate_act(body, key, entry)
        observe(root, key, entry["url"], None, verify, client)


def validate_act(body, key, entry):
    page = body.decode("cp1252")
    if "<title>Lei Ordinária</title>" not in page or not page.rstrip().lower().endswith("</html>"):
        raise ValueError("unexpected ALERJ response")
    sections = re.split(r'<a\s+name="_Section1"\s*>', page, maxsplit=1, flags=re.I)
    if len(sections) != 2:
        raise ValueError("ALERJ response missing document identity")
    # The section toggle links back to this very document, including the Lotus Notes ID.
    link = re.search(r'<a\s+href="([^"]+)"', sections[1], re.I)
    if not link or link[1].split("?", 1)[0].rsplit("/", 1)[-1].lower() != key:
        raise ValueError("ALERJ response identity differs from the requested publisher ID")
    if entry["year"] is not None:
        identity = re.search(r"Lei nº\s*(\d+)\s*/\s*(\d{4})", plain(sections[0]), re.I)
        if not identity or (int(identity[1]), int(identity[2])) != (int(entry["number"]), entry["year"]):
            raise ValueError("ALERJ response identity differs from the listing year or law number")



if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("listings", nargs="+", type=Path)
    cli.add_argument("--offline", action="store_true")
    args = cli.parse_args()
    freeze(args.listings, args.output, None if args.offline else PublisherClient(ORIGIN))
