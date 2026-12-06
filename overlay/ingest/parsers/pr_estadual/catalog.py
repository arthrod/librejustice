"""Normalize the pinned annual inventories without manufacturing law text or status."""
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import tarfile
from urllib.parse import parse_qs, urlsplit

from overlay.ingest.core.runner import FailedRecord, InventoryResult, REPO_ROOT
from overlay.ingest.parsers.federal.official_sources import _parse_pt_date_parts
from overlay.ingest.parsers.pr_estadual.inventory import annual_records


def law_identity(title):
    heading = re.fullmatch(r"Lei\s+([\d.]+)\s*-\s*(\d{1,2})[º°]?\s+de\s+(\w+)\s+de\s+(\d{4})[./]?(?:\s*-\s*REPUBLICADA)?",
                           title, re.I)
    if not heading:
        raise ValueError("unrecognized published law heading")
    date = _parse_pt_date_parts(heading[2], heading[3], heading[4])
    if date is None:
        raise ValueError("invalid published law date")
    number = heading[1].replace(".", "")
    return date, number


def metadata(aid, row, receipt, manifest):
    date, number = law_identity(row["title"])
    doc = {
        "id": f"urn:lex:br;parana:estadual:lei:{date};{number}",
        "source_id": manifest["source_id"], "jurisdiction": manifest["jurisdiction"],
        "doc_type": "lei", "number": number, "date": str(date), "title": row["title"],
        "ementa": row["summary"], "text": "", "articles": [], "status": "unknown",
        "consolidated": False, "availability": "metadata_only", "publisher_id": aid,
        "source_url": receipt["url"], "fetched_at": receipt["fetched_at"],
        "capture": {"sha256": receipt["sha256"], "media_type": "text/html", "role": "inventory",
                    "retrieved_at": receipt["fetched_at"]},
        "licence": manifest["licence_note"], "schema_version": "1.1.0",
    }
    if row["publication_date"]:
        try:
            doc["publication_date"] = datetime.strptime(row["publication_date"], "%d/%m/%Y").date().isoformat()
        except ValueError:
            doc["publisher_publication_date"] = row["publication_date"]
    return doc


def read_annual_catalog(archive, ledger):
    expected = {year + ".html" for year in ledger["years"]}
    rows = {}
    conflicts = set()
    with tarfile.open(archive, "r:gz") as bundle:
        members = bundle.getmembers()
        if len(members) != len(expected) or {m.name for m in members} != expected:
            raise ValueError("Paraná archive membership differs from receipt ledger")
        for member in members:
            if not member.isfile():
                raise ValueError("expected regular HTML capture in Paraná archive")
            receipt = ledger["years"][member.name[:-5]]
            data = bundle.extractfile(member).read()
            if hashlib.sha256(data).hexdigest() != receipt["sha256"]:
                raise ValueError("Paraná annual page digest mismatch")
            annual = annual_records(data)
            if len(annual) != receipt["count"]:
                raise ValueError("Paraná annual count differs from its receipt")
            for aid, record in annual.items():
                if aid in rows and rows[aid][0] != record:
                    conflicts.add(aid)
                rows[aid] = record, receipt
    if len(rows) != ledger["unique_portal_ids"]:
        raise ValueError("Paraná distinct portal count disagrees with source ledger")

    return rows, conflicts


def parse_catalog(archive, manifest, parse_act):
    query = manifest["index_count_query"]
    ledger = (REPO_ROOT / query["receipt_path"]).read_bytes()
    if hashlib.sha256(ledger).hexdigest() != query["receipt_sha256"]:
        raise ValueError("Paraná annual receipt ledger digest mismatch")
    ledger = json.loads(ledger)
    rows, conflicts = read_annual_catalog(archive, ledger)
    act, = parse_act(REPO_ROOT / query["capture"]["path"], manifest)
    act_id = parse_qs(urlsplit(act["source_url"]).query)["codAto"][0]
    if act_id not in rows:
        raise ValueError("pinned Paraná law absent from frozen inventories")
    documents = []
    failures = []
    for aid, (row, receipt) in rows.items():
        try:
            if aid in conflicts:
                raise ValueError("conflicting published identity across annual catalogs")
            doc = metadata(aid, row, receipt, manifest)
            if aid == act_id:
                if doc["id"] != act["id"]:
                    raise ValueError("act and annual catalog identities disagree")
                doc = dict(act, publisher_id=aid, ementa=row["summary"])
            documents.append(doc)
        except ValueError as exc:
            failures.append(FailedRecord(aid, str(exc), receipt["url"]))
    identities = Counter(doc["id"] for doc in documents)
    for doc in documents:
        if identities[doc["id"]] > 1:
            # Each official entry remains addressable; their number and date coincide.
            doc["publisher_law_reference"] = doc["id"]
            doc["id"] = f"urn:jl:pr_estadual:lei:{doc['date']};portal-{doc['publisher_id']}"
    return InventoryResult(len(rows), documents, failures, index_count=len(rows))
