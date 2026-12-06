"""Acquire or diff complete ALEP snapshots using the documented public HTTP endpoint."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from overlay.ingest.core.publisher_archive import observe
from overlay.ingest.core.publisher_http import PublisherClient
from overlay.ingest.parsers.pr_estadual.alep import ENDPOINT, TYPES, validate_result, verified_response


def refresh(root, client):
    root = Path(root)
    ledger = {}
    for code in TYPES:
        def read(key, limit, complete):
            fields = {"codigoTipoNormaLegal": code, "numeroMaximoRegistro": limit}
            def validate(raw):
                payload = json.loads(raw)
                validate_result(payload, code, require_complete=complete)
                if complete and payload["totalRegistrosSemLimitador"] != limit:
                    raise ValueError("publisher count changed during acquisition; start a new snapshot")
                return payload["totalRegistrosSemLimitador"]
            count = observe(root, key, ENDPOINT, fields, validate, client)
            receipt = json.loads((root / "receipts" / (key + ".json")).read_bytes())
            receipt["request"] = receipt.pop("form")
            ledger[key] = receipt
            return count
        total = read(f"total-{code}", 1, False)
        read("all-1" if code == 1 else f"type-{code}", total, True)
    with NamedTemporaryFile(dir=root, mode="w", delete=False) as out:
        json.dump(ledger, out, ensure_ascii=False, indent=2)
        out.write("\n")
    Path(out.name).replace(root / "receipts.json")


def grouped(root):
    root = Path(root)
    ledger = json.loads((root / "receipts.json").read_bytes())
    records = defaultdict(list)
    for code in TYPES:
        key = "all-1" if code == 1 else f"type-{code}"
        payload, _ = verified_response(root, ledger, key)
        for row in validate_result(payload, code):
            records[f"{code}/{row['codigo']}"].append(row)
    return records


def fingerprint(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def compare(previous, current):
    changed = {}
    for key in sorted(current.keys() & previous.keys()):
        old, new = previous[key], current[key]
        if Counter(map(fingerprint, old)) == Counter(map(fingerprint, new)):
            continue
        field_names = set().union(*(row.keys() for row in old + new))
        changed[key] = sorted(field for field in field_names if
                              Counter(fingerprint(row[field]) for row in old if field in row) !=
                              Counter(fingerprint(row[field]) for row in new if field in row))
        if not changed[key]:
            changed[key] = ["movement_row_association"]
    return {"added": sorted(current.keys() - previous.keys()), "removed": sorted(previous.keys() - current.keys()),
            "changed": changed}


def changes(previous, current):
    return compare(grouped(previous), grouped(current))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    fetch = commands.add_parser("fetch", help="Use a new output directory for each observation")
    fetch.add_argument("output", type=Path)
    diff = commands.add_parser("diff")
    diff.add_argument("previous", type=Path)
    diff.add_argument("current", type=Path)
    args = cli.parse_args()
    if args.action == "fetch":
        origin = urlsplit(ENDPOINT)
        refresh(args.output, PublisherClient(origin.scheme + "://" + origin.netloc, public_http=True, json_body=True))
    else:
        print(json.dumps(changes(args.previous, args.current), indent=2, ensure_ascii=False))
