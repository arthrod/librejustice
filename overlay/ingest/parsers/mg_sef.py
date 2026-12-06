"""Offline import of the verified SEF annual directory and registered originals."""
import csv
import gzip
import hashlib
import json
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urljoin

import yaml

from overlay.ingest.core.runner import FailedRecord, InventoryResult, MANIFESTS_DIR, REPO_ROOT
from overlay.ingest.parsers.regional_html import RegionalHtmlAdapter


class AnnualLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = set()

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href", "")
        if tag == "a" and "/leis/2024/l" in href:
            self.links.add(href)


def parse_inventory(raw_input, manifest):
    survey = json.loads((MANIFESTS_DIR / "state-sources.json").read_bytes())
    directory = next(row["partial_inventory"] for row in survey if row["uf"] == "MG")
    if manifest["url"] != directory["url"]:
        raise ValueError("SEF annual directory URL differs from the publisher capture")
    register = yaml.safe_load((REPO_ROOT / "overlay/fixtures/captures.yaml").read_bytes())
    by_url = {row["url"]: row for row in register["captures"]}
    with (REPO_ROOT / "overlay/inventories/mg_estadual/acts.csv").open() as source:
        annual = [row for row in csv.DictReader(source) if row["year"] == str(directory["year"])]
    index = gzip.decompress((REPO_ROOT / directory["path"]).read_bytes())
    if hashlib.sha256(index).hexdigest() != directory["sha256"]:
        raise ValueError("SEF annual directory capture digest differs")
    parser = AnnualLinks()
    parser.feed(index.decode("cp1252"))
    parser.close()
    expected = sorted(parser.links)
    if sorted(a["first_href"] for a in annual) != expected or len(annual) != directory["count"]:
        raise ValueError("SEF chronological and annual directories disagree")
    annual_path = REPO_ROOT / directory["path"]
    is_directory = raw_input == manifest["url"] or (
        isinstance(raw_input, Path) and raw_input.resolve() == annual_path
    ) or (isinstance(raw_input, bytes) and raw_input in (index, annual_path.read_bytes()))
    single = not is_directory
    if single:
        # Keep explicit fixture replay bound to the requested publisher identity.
        selected = []
        for row in annual:
            url = urljoin(directory["url"], row["first_href"])
            receipt = by_url[url]
            path = REPO_ROOT / receipt["path"]
            if raw_input == url or (isinstance(raw_input, Path) and raw_input.resolve() == path):
                selected.append(row)
            elif isinstance(raw_input, bytes):
                stored = path.read_bytes()
                if raw_input == stored or raw_input == gzip.decompress(stored):
                    selected.append(row)
        if not selected:
            return RegionalHtmlAdapter(raw_input, manifest).inventory()
        annual = selected
    documents, failures = [], []
    for row in annual:
        url = urljoin(directory["url"], row["first_href"])
        uid = f"urn:jl:mg_estadual:lei:{row['date']};{row['number']}"
        try:
            receipt = by_url[url]
            stored = (REPO_ROOT / receipt["path"]).read_bytes()
            if hashlib.sha256(stored).hexdigest() != receipt["sha256"]:
                raise ValueError("SEF stored capture digest differs")
            raw = gzip.decompress(stored)
            act = {**receipt, "id": uid, "law_date": row["date"], "title": f"Lei {row['number']}",
                   "sha256": hashlib.sha256(raw).hexdigest()}
            adapter = RegionalHtmlAdapter(raw, manifest, indexed_act=act)
            documents.append(adapter.parse(adapter.fetch(act)))
        except (OSError, EOFError, KeyError, ValueError) as exc:
            failures.append(FailedRecord(uid, str(exc), url, fatal=True))
    return InventoryResult(len(annual), documents, failures, index_count=None if single else len(expected))


def parse(raw_input, manifest):
    result = parse_inventory(raw_input, manifest)
    for failure in result.failures:
        raise ValueError(failure.error)
    yield from result.documents
