"""Replay the non-paginated annual act list returned by the Paraná state portal."""
import re
from html.parser import HTMLParser


FIELDS = {"epigrafeAto": "title", "descricaoItemAto": "summary", "dataPublicacao": "publication_date"}


class AnnualList(HTMLParser):
    def __init__(self):
        super().__init__()
        self.records = {}
        self.active = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag != "div":
            return
        ident = dict(attrs).get("id", "")
        match = re.fullmatch(r"(\d+)_(epigrafeAto|descricaoItemAto|dataPublicacao)", ident)
        if match:
            self.active = match.group(1), FIELDS[match.group(2)]
            self.parts = []

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "div" and self.active:
            act, field = self.active
            record = self.records.setdefault(act, {})
            if field in record:
                raise ValueError(f"duplicate field {field} for portal act {act}")
            record[field] = " ".join("".join(self.parts).split())
            self.active = None


def annual_records(capture):
    page = capture.decode("utf-8")
    total = re.search(r"(\d+) registro\(s\) listado\(s\)", page)
    if not total:
        raise ValueError("publisher did not declare the inventory total")
    parser = AnnualList()
    parser.feed(page)
    parser.close()
    if len(parser.records) != int(total.group(1)):
        raise ValueError("act IDs disagree with the publisher's list total")
    for act, record in parser.records.items():
        if set(record) != set(FIELDS.values()) or not record["title"]:
            raise ValueError(f"incomplete inventory fields for portal act {act}")
    return parser.records


def differences(previous, current):
    """Compare two observations by the portal ID; retain every changed field name."""
    changed = {}
    for act in sorted(previous.keys() & current.keys()):
        older, newer = previous[act], current[act]
        fields = sorted(key for key in older.keys() | newer.keys() if older.get(key) != newer.get(key))
        if fields:
            changed[act] = fields
    return {
        "added": sorted(current.keys() - previous.keys()),
        "removed": sorted(previous.keys() - current.keys()),
        "changed": changed,
    }


if __name__ == "__main__":
    import argparse
    import gzip
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Publisher HTML, optionally gzip compressed")
    parser.add_argument("--previous", type=Path, help="Earlier capture for the same year and type")
    args = parser.parse_args()

    def read(path):
        data = path.read_bytes()
        return annual_records(gzip.decompress(data) if path.suffix == ".gz" else data)

    result = read(args.capture)
    if args.previous:
        result = differences(read(args.previous), result)
    print(json.dumps(result, sort_keys=True, ensure_ascii=False, indent=2))
