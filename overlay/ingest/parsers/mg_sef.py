"""Offline import of the verified SEF annual directory and registered originals."""
import csv
from datetime import date, datetime
import gzip
import hashlib
import json
import re
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urljoin

import yaml

from overlay.ingest.core.runner import FailedRecord, InventoryResult, MANIFESTS_DIR, REPO_ROOT
from overlay.ingest.parsers.regional_html import RegionalHtmlAdapter
from overlay.ingest.parsers.regional_html.mg import CHRONOLOGICAL_URL
from overlay.inventories.mg_estadual.replay import CAPTURE, directory_rows


REVIEWED = {
    "1989-9944", "1990-10102",
    "2020-23589", "2020-23628", "2020-23637", "2020-23653", "2020-23705",
    "2021-23801", "2021-23840", "2021-23858", "2021-23869", "2021-23894", "2021-23954", "2021-24029",
    "2022-24112", "2022-24215",
    "2023-24398", "2023-24471", "2023-24612", "2023-24613", "2023-24632",
    "2025-25144", "2025-25298", "2025-25359", "2025-25367", "2025-25378",
    "2025-25525", "2025-25540", "2025-25618", "2025-25626",
    "2026-25716", "2026-25933", "2026-25974",
}


class AnnualLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = set()

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href", "")
        if tag == "a" and "/leis/2024/l" in href:
            self.links.add(href)


def apply_assembly_commencement(document, observed):
    if not observed:
        return
    if (document["capture"]["sha256"] != observed["sef_sha256"]
            or document.get("publication_date") != observed["publication_date"]):
        raise ValueError("ALMG commencement observation is bound to a different SEF edition")
    expected_url = f"https://www.almg.gov.br/legislacao-mineira/LEI/{document['number']}/{document['date'][:4]}"
    notice = re.fullmatch(r"Esta lei entra em vigor em (\d{1,2}/\d{1,2}/\d{4})\.", observed["reference_text"])
    if observed["source_url"] != expected_url or observed["reference_field"] != "Vigência" or not notice:
        raise ValueError("ALMG commencement observation differs from the act identity or notice format")
    clauses = [article for article in document["articles"] if article["number"] == observed["article"]]
    published = date.fromisoformat(observed["publication_date"])
    commenced = date.fromisoformat(observed["commencement_date"])
    if (len(clauses) != 1 or commenced <= published
            or commenced != datetime.strptime(notice[1], "%d/%m/%Y").date()
            or document.get("commencement_date") not in (None, observed["commencement_date"])):
        raise ValueError("ALMG commencement observation conflicts with the SEF act")
    document.update(commencement_date=commenced.isoformat(), commencement_evidence={
        "method": "reviewed_publisher_notice", "source_url": observed["source_url"],
        "observed_on": observed["observed_on"],
        "reference_field": observed["reference_field"], "reference_text": observed["reference_text"],
        "article": observed["article"], "text": clauses[0]["text"],
        "sef_sha256": observed["sef_sha256"],
    })


def catalogue_document(row, manifest, evidence):
    url = urljoin(CHRONOLOGICAL_URL, row["first_href"])
    uid = f"urn:jl:mg_estadual:lei:{row['date']};{row['number']}"
    return dict(
        id=uid, source_id=manifest["source_id"], jurisdiction=manifest["jurisdiction"],
        doc_type="lei", number=row["number"], year=int(row["year"]), date=row["date"],
        date_source="publisher_catalogue", title=f"Lei nº {row['number']}/{row['year']}",
        text="", articles=[], availability="metadata_only",
        metadata_only_reason="no_verified_original_in_import", status="unknown", consolidated=False,
        source_url=url, fetched_at=evidence["retrieved_at"], licence=manifest["licence_note"],
        schema_version=manifest["schema_version"], capture=evidence,
        inventory_page={"url": CHRONOLOGICAL_URL, "sha256": evidence["sha256"]},
    )


def parse_inventory(raw_input, manifest):
    survey = json.loads((MANIFESTS_DIR / "state-sources.json").read_bytes())
    directory = next(row["partial_inventory"] for row in survey if row["uf"] == "MG")
    if manifest["url"] not in (directory["url"], CHRONOLOGICAL_URL):
        raise ValueError("SEF annual directory URL differs from the publisher capture")
    register = yaml.safe_load((REPO_ROOT / "overlay/fixtures/captures.yaml").read_bytes())
    by_url = {row["url"]: row for row in register["captures"]}
    with (REPO_ROOT / "overlay/inventories/mg_estadual/acts.csv").open() as source:
        rows = list(csv.DictReader(source))
    if [tuple(row.values()) for row in rows] != [tuple(map(str, row)) for row in directory_rows()]:
        raise ValueError("SEF identity list differs from the frozen chronological directory")
    rows = [row for row in rows if row["labelled_federal"] == "False"]
    chronological = raw_input == CHRONOLOGICAL_URL or (
        isinstance(raw_input, Path) and raw_input.resolve() == CAPTURE
    ) or (isinstance(raw_input, bytes) and raw_input in (CAPTURE.read_bytes(), gzip.decompress(CAPTURE.read_bytes())))
    annual = [row for row in rows if row["year"] == str(directory["year"])]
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
    is_directory = chronological or raw_input == directory["url"] or (
        isinstance(raw_input, Path) and raw_input.resolve() == annual_path
    ) or (isinstance(raw_input, bytes) and raw_input in (index, annual_path.read_bytes()))
    single = not is_directory
    if single or chronological:
        archive = Path("overlay/inventories/mg_estadual/chronological")
        reviewed = {f"{row['year']}-{row['number']}": row for row in rows
                    if f"{row['year']}-{row['number']}" in REVIEWED}
        if reviewed.keys() != REVIEWED:
            raise ValueError("Reviewed SEF identities differ from the chronological directory")
        for key, row in reviewed.items():
            receipt = json.loads((REPO_ROOT / archive / "receipts" / f"{key}.json").read_bytes())
            url = urljoin(CHRONOLOGICAL_URL, row["first_href"])
            if receipt["url"] != url or receipt["form"] is not None:
                raise ValueError("Reviewed SEF capture differs from the indexed request")
            by_url[url] = {**receipt, "raw_sha256": receipt["sha256"],
                           "path": str(archive / "blobs" / (receipt["sha256"] + ".gz"))}
            annual.append(row)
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
    observations = json.loads((REPO_ROOT / "overlay/inventories/mg_estadual/almg-commencement.json").read_bytes())
    documents, failures = [], []
    for row in annual:
        url = urljoin(directory["url"], row["first_href"])
        uid = f"urn:jl:mg_estadual:lei:{row['date']};{row['number']}"
        try:
            receipt = by_url[url]
            stored = (REPO_ROOT / receipt["path"]).read_bytes()
            if "raw_sha256" not in receipt and hashlib.sha256(stored).hexdigest() != receipt["sha256"]:
                raise ValueError("SEF stored capture digest differs")
            raw = gzip.decompress(stored)
            if "raw_sha256" in receipt and hashlib.sha256(raw).hexdigest() != receipt["raw_sha256"]:
                raise ValueError("SEF chronological capture digest differs")
            act = {**receipt, "id": uid, "law_date": row["date"], "title": f"Lei {row['number']}",
                   "sha256": hashlib.sha256(raw).hexdigest()}
            adapter = RegionalHtmlAdapter(raw, manifest, indexed_act=act)
            document = adapter.parse(adapter.fetch(act))
            apply_assembly_commencement(document, observations.get(uid))
            documents.append(document)
        except (OSError, EOFError, KeyError, ValueError) as exc:
            failures.append(FailedRecord(uid, str(exc), url, fatal=True))
    count = len(annual)
    if chronological:
        receipt = by_url[CHRONOLOGICAL_URL]
        evidence = dict(sha256=hashlib.sha256(gzip.decompress(CAPTURE.read_bytes())).hexdigest(),
                        retrieved_at=receipt["fetched_at"], media_type="text/html", role="inventory")
        selected = {(row["year"], row["number"]) for row in annual}
        missing = [row for row in rows if (row["year"], row["number"]) not in selected]
        documents.extend(catalogue_document(row, manifest, evidence) for row in missing)
        count += len(missing)
    return InventoryResult(count, documents, failures, index_count=None if single else count)


def parse(raw_input, manifest):
    result = parse_inventory(raw_input, manifest)
    for failure in result.failures:
        raise ValueError(failure.error)
    yield from result.documents
