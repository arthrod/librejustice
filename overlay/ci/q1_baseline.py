"""Replay historical publisher text and catalogue metadata for the Q1 draw offline."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

import yaml

from overlay.ci import q1_federal
from overlay.ingest.parsers.federal import senate_acquisition
from overlay.ci.q1_pr import read_freeze
from overlay.ingest.parsers.pr_estadual import parser as pr_parser
from overlay.ingest.parsers.pr_estadual.catalog import metadata
from overlay.ingest.parsers.rj_estadual import parser as rj_parser
from overlay.ingest.parsers.rj_estadual.pagination import enumerate_pages
from overlay.ingest.parsers.sapl.parser import parse_snapshot


OVERLAY = Path(__file__).resolve().parents[1]
PILOT = OVERLAY / "inventories/federal/pilot"


def _federal_pilot(path, docs):
    hashes = json.loads((PILOT / "summary.json").read_bytes())["sha256"]
    ledger = (PILOT / "ledger.jsonl").read_bytes()
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != hashes["federal.jsonl"] or sha256(ledger).hexdigest() != hashes["ledger.jsonl"]:
        raise ValueError("federal pilot snapshot or ID ledger digest differs from pinned summary")
    bindings = {row["id"]: (row["replay"]["senate_id"], row["senate_type"]) for row in map(json.loads, ledger.splitlines())}
    for doc in map(json.loads, raw.splitlines()):
        uid, kind = bindings[doc["id"]]
        key = f"federal_senate:{uid}"
        if key in docs:
            row = docs[key]
            if (doc["date"], doc["number"], kind) == (row["date"], row["number"], row["senate_type"]):
                docs[key] = doc


def _federal(root, snapshot):
    acts = {}
    q1_federal.load(root, acts_by_id=acts)
    documents = {
        key: dict(id=key, source_id="federal", date=row["date"], number=row["number"], senate_type=row["type"],
                  text="", articles=[], availability="metadata_only")
        for key, row in acts.items()
    }
    expected = json.loads((senate_acquisition.DATA / "acquisition-summary.json").read_bytes())
    with TemporaryDirectory() as directory:
        archive = Path(directory)
        if senate_acquisition.replay(archive, []) != expected:
            raise ValueError("historical federal acquisition differs from its pinned ledger")
        with (archive / "acts.jsonl").open() as ledger:
            for line in ledger:
                row = json.loads(line)
                key = f"federal_senate:{row['senate_id']}"
                if key not in documents:
                    continue
                doc = documents[key]
                if (row["date"], row["number"], row["type"]) != (doc["date"], doc["number"], doc["senate_type"]):
                    continue
                if versions := row["versions"]:
                    # Preserve the publisher's original edition when the archive contains both.
                    version = next((v for v in versions if v["role"] == "original"), versions[0])
                    doc.update(availability="full_text", text=version["text"], articles=version["articles"],
                               consolidated=version["role"] == "compiled", source_url=version["url"],
                               fetched_at="unrecorded",
                               capture={"role": "original_text" if version["role"] == "original" else "consolidated_text",
                                        "sha256": version["sha256"], "media_type": "text/html",
                                        "retrieved_at": "unrecorded"})
    if snapshot is not None:
        path = Path(snapshot)
        _federal_pilot(path / "federal.jsonl" if path.is_dir() else path, documents)
    return documents


def _rj(root, manifest):
    page_count = len(list((root / "receipts").glob("*.json")))
    index = enumerate_pages(root, limit=page_count)
    documents = {}
    for uid, row in index["records"].items():
        key = f"rj_estadual:{uid}"
        documents[key] = dict(id=key, source_id="rj_estadual", number=row["number"], year=row["year"],
                              date=None, availability="metadata_only", text="", articles=[])
    historical = OVERLAY / "fixtures/raw/rj_estadual"
    for doc in rj_parser.parse_inventory(historical, manifest).documents:
        uid = urlsplit(doc["source_url"]).path.rsplit("/", 1)[-1].lower()
        key = f"rj_estadual:{uid}"
        if key in documents:
            row = index["records"][uid]
            if (row["number"], row["year"]) == (doc["number"], int(doc["date"][:4])):
                documents[key] = doc
    return documents


def load(source: str, root: Path, federal_snapshot: Path | None = None, *, ledger_sha256=None):
    """Map publisher-qualified IDs to historical documents; textless entries retain their identity."""
    if source == "federal":
        return _federal(root, federal_snapshot)
    if source not in {"ac", "pr", "rj"}:
        raise ValueError(f"unsupported Q1 source {source}")
    manifest = yaml.safe_load((OVERLAY / f"manifests/{source}_estadual.yaml").read_bytes())
    if source == "rj":
        return _rj(root, manifest)
    if source == "ac":
        result, evidence = parse_snapshot(root, manifest, include_acquisition=False)
        if evidence["status"] != "complete":
            raise ValueError("Acre historical baseline requires a complete freeze")
        return {doc["id"]: doc for doc in result.documents}
    _, _, records, conflicts = read_freeze(root, ledger_sha256)
    capture = manifest["index_count_query"]["capture"]
    act, = pr_parser.parse(OVERLAY.parent / capture["path"], manifest)
    act_id, = parse_qs(urlsplit(act["source_url"]).query)["codAto"]
    documents = {}
    for uid, (row, receipt) in records.items():
        if uid in conflicts:
            continue
        try:
            doc = metadata(uid, row, receipt, manifest)
        except ValueError:
            continue  # Preserve the inventory seat with an absent historical record.
        if uid == act_id and doc["id"] == act["id"] and doc["title"] == act["title"]:
            doc = dict(act, publisher_id=uid)
        documents[f"pr_estadual:{uid}"] = doc
    return documents
