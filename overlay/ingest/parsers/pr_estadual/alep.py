"""Reconcile ALEP's independently published limits, type codes and movement rows."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

ENDPOINT = "http://webservices.assembleia.pr.leg.br/api/public/norma-legal/filtrar"
TYPES = {1: "ordinary_laws", 2: "complementary_laws", 5: "constitutional_amendments"}


def validate_result(response, code, year=None, *, require_complete=True):
    rows = response.get("lista")
    total = response.get("totalRegistrosSemLimitador")
    if response.get("sucesso") is not True or not isinstance(rows, list) or type(total) is not int or total < 0:
        raise ValueError("unrecognized ALEP publisher response")
    if len(rows) > total or (require_complete and len(rows) != total):
        raise ValueError("truncated ALEP response")
    for row in rows:
        if row.get("codigoTipoNormaLegal") != code or type(row.get("codigo")) is not int:
            raise ValueError("unexpected ALEP type or record ID")
        if year is not None and row.get("ano") != year:
            raise ValueError("ALEP returned a record outside the requested year")
    return rows


def verified_response(root, ledger, key):
    meta = ledger[key]
    if meta["url"] != ENDPOINT:
        raise ValueError("ALEP receipt origin differs from the published endpoint")
    body = gzip.decompress((root / "blobs" / (meta["sha256"] + ".gz")).read_bytes())
    if hashlib.sha256(body).hexdigest() != meta["sha256"]:
        raise ValueError("ALEP frozen response differs from receipt")
    return json.loads(body), meta["request"]


def audit(root):
    root = Path(root)
    ledger = json.loads((root / "receipts.json").read_bytes())
    report = {}
    for code, name in TYPES.items():
        probe, query = verified_response(root, ledger, f"total-{code}")
        if query != {"codigoTipoNormaLegal": code, "numeroMaximoRegistro": 1}:
            raise ValueError("wrong ALEP total probe")
        validate_result(probe, code, require_complete=False)
        declared = probe["totalRegistrosSemLimitador"]
        rows = []
        for key, meta in ledger.items():
            fields = meta["request"]
            if fields.get("codigoTipoNormaLegal") != code or key.startswith("total-"):
                continue
            payload, _ = verified_response(root, ledger, key)
            if code == 1 and key == "type-1":
                # This capped unfiltered preview overlaps the annual partitions.
                validate_result(payload, code, require_complete=False)
                continue
            rows.extend(validate_result(payload, code, fields.get("ano")))
        ids = {row["codigo"] for row in rows}
        years = Counter(str(row["ano"]) for row in rows)
        report[name] = {
            "publisher_total_rows": declared, "captured_rows": len(rows), "unique_publisher_ids": len(ids),
            "additional_rows_for_repeated_ids": len(rows) - len(ids),
            "unreconciled_rows": declared - len(rows),
            "counts_by_year": dict(sorted(years.items())),
            "publisher_legislative_outcomes": dict(sorted(Counter(
                row.get("conclusaoMovimentacao") or "unknown" for row in rows).items())),
        }
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    print(json.dumps(audit(cli.parse_args().archive), ensure_ascii=False, indent=2))
