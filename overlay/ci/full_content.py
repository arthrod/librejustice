"""Reconcile four official source snapshots before treating them as full-text corpora."""

import argparse
import gzip
import hashlib
import xml.etree.ElementTree as ET
from collections import Counter
import json
from pathlib import Path
import re
import sys

from overlay.ci.annex_inventory import audit_receipts

SOURCES = ("federal", "sp_estadual", "sp_municipal", "cvm")


def records(root, source):
    with (root / f"{source}.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def content_gap(doc):
    if doc.get("availability") != "full_text":
        return "metadata_only"
    if not isinstance(doc.get("text"), str) or not doc["text"].strip():
        return "empty_text"
    capture = doc.get("capture") or {}
    if capture.get("role") not in {"original_text", "consolidated_text", "amending_act", "act_record"}:
        return "missing_text_capture"
    if not re.fullmatch("[0-9a-f]{64}", str(capture.get("sha256", ""))) or not doc.get("source_url"):
        return "missing_provenance"
    return None


STATE_INVENTORY = Path(__file__).resolve().parents[1] / "inventories/sp_estadual"


def alesp_inventory_ids(directory):
    from overlay.ingest.parsers.sp_estadual.alesp import DEFAULT_ID_TIPO_MAP, _build_urn, _parse_xml_date

    summary = json.loads((directory / "summary.json").read_text())
    with gzip.open(directory / "normas.xml.gz", "rb") as capture:
        if hashlib.file_digest(capture, "sha256").hexdigest() != summary["sha256"]:
            raise ValueError("ALESP inventory digest mismatch")
        capture.seek(0)
        identifiers = {}
        multiplicity = Counter()
        for _, row in ET.iterparse(capture):
            if row.tag == "norma":
                identifier = (row.findtext("idNorma") or "").strip()
                if not identifier or identifier in identifiers:
                    raise ValueError("Missing or duplicate ALESP inventory identifier")
                kind = DEFAULT_ID_TIPO_MAP.get((row.findtext("idTipo") or "").strip(), "norma")
                date = _parse_xml_date(row.findtext("data"))
                number = (row.findtext("numero") or "").strip()
                if kind == "constituicao" and date and number in {"", "0"}:
                    number = date[:4]
                urn = _build_urn(doc_type=kind, date_str=date, number=number, id_norma=identifier) if date else None
                identifiers[identifier] = (urn, kind, date)
                multiplicity[urn] += 1
                row.clear()
    if not identifiers or len(identifiers) != summary["inventory_count"]:
        raise ValueError("ALESP inventory count mismatch")
    return {
        key: (f"urn:jl:sp_estadual:{kind}:{date};{key}" if urn and multiplicity[urn] > 1 else urn)
        for key, (urn, kind, date) in identifiers.items()
    }


def audit_source(source, store, baseline, gaps, *, state_inventory=None):
    from overlay.ingest.core.store import previous_alesp_ids

    publisher_ids = alesp_inventory_ids(state_inventory or STATE_INVENTORY) if source == "sp_estadual" else {}
    expected = set()
    for prior_doc in records(baseline, source):
        identifier = prior_doc["id"]
        publisher_id = str(prior_doc.get("id_norma", ""))
        current = publisher_ids.get(publisher_id)
        if current and identifier in previous_alesp_ids(current, publisher_id):
            identifier = current
        expected.add(identifier)
    seen = set()
    aliases = {}
    publications = {}
    problems = Counter()
    with_text = 0

    def gap(reason, identifier=None, url=None):
        problems[reason] += 1
        print(json.dumps(dict(source=source, reason=reason, id=identifier, url=url),
                         ensure_ascii=False), file=gaps)

    if (baseline / f"{source}.jsonl").samefile(store / f"{source}.jsonl"):
        gap("inventory_is_store")

    prior = json.loads((baseline / "reports" / f"{source}.json").read_text())
    report = json.loads((store / "reports" / f"{source}.json").read_text())
    for doc in records(store, source):
        identifier = doc["id"]
        if identifier in seen:
            gap("duplicate_store_id", identifier)
            continue
        seen.add(identifier)
        if source == "sp_estadual":
            publisher_id = str(doc.get("id_norma", ""))
            if publisher_id in publisher_ids:
                if publisher_ids.pop(publisher_id) != identifier:
                    gap("mismatched_publisher_identity", identifier)
            else:
                gap("unknown_or_duplicate_publisher_id", identifier)

        if source in {"federal", "cvm"}:
            publications[identifier] = (doc.get("capture") or {}).get("sha256")
        discovery = doc.get("discovery", {})
        old = discovery.get("id")
        if source == "federal" and old in expected and old != identifier:
            # The register corrects the discovery date; jurisdiction, type,
            # signing year and number still identify the same act.
            pattern = r"(urn:lex:br:federal:[^:]+:\d{4})-\d{2}-\d{2};(\d+)"
            previous = re.fullmatch(pattern, old)
            current = re.fullmatch(pattern, identifier)
            lookup = discovery.get("identity_lookup", {})
            if (previous and current and previous.groups() == current.groups()
                    and lookup.get("url") == "https://legis.senado.leg.br/dadosabertos/legislacao/lista?numero=" + current[2]
                    and re.fullmatch("[0-9a-f]{64}", str(lookup.get("sha256", "")))):
                if old in aliases:
                    gap("ambiguous_discovery_id", old)
                aliases[old] = identifier
        reason = content_gap(doc)
        if doc.get("source_id") != source:
            reason = "wrong_source"
        if reason:
            gap(reason, identifier, doc.get("source_url"))
        else:
            with_text += 1
            if source == "sp_municipal" and not (doc.get("annex_receipt") or {}).get("attachments"):
                # A publisher index can omit a separately filed municipal drawing.
                # Some schedules are printed inline and need inspection of the primary.
                if re.search(r"\b(?:planta|mapa|desenho|quadro|tabela)s?\s+(?:anex[ao]s?|em anexo)\b",
                             doc["text"], re.I):
                    gap("annex_reference_requires_verification", identifier, doc.get("source_url"))
    for publisher_id in sorted(publisher_ids):
        gap("missing_publisher_id", publisher_id)
    for identifier in sorted(aliases.keys() & seen):
        gap("duplicate_discovery_id", identifier)
    for identifier in sorted(expected - seen - aliases.keys()):
        gap("missing_inventory_id", identifier)
    for identifier in sorted(seen - expected - set(aliases.values())):
        gap("unexpected_store_id", identifier)
    if not expected or not seen:
        gap("empty_inventory")
    if source in {"federal", "cvm"}:
        audit_receipts(source, store / "reports", report.get("annex_inventory"), publications, gap)
    if report.get("pending_annex_checks") or report.get("failed_annex_checks"):
        gap("annex_checks_incomplete")
    count = report.get("inventory_count")
    if (report.get("source_id") != source or report.get("status") != "ok"
            or report.get("store_count") != len(seen)
            or not isinstance(count, int) or count < len(seen)
            or count < prior["inventory_count"]
            or (count > len(seen) and (
                count - len(seen) != prior["inventory_count"] - len(expected)
                or count - len(seen) > prior.get("duplicate", 0) + prior.get("updated", 0)
                or count - len(seen) > report.get("duplicate", 0) + report.get("updated", 0)))
            or report.get("failed") != 0 or report.get("invalid") != 0
            or report.get("missing_core_set") != [] or report.get("full_text") != len(seen)
            or report.get("metadata_only") != 0):
        gap("inventory_report_incomplete")
    return dict(source=source, inventory=count, baseline_ids=len(expected), distinct=len(seen),
                with_text=with_text, gaps=dict(problems), complete=not problems)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path, help="Directory with four JSONL stores and reports/")
    parser.add_argument("baseline", type=Path, help="Independent prior inventory JSONL directory")
    parser.add_argument("--gaps", type=Path, required=True, help="New JSONL output for missing acts")
    args = parser.parse_args()
    results = []
    with args.gaps.open("x", encoding="utf-8") as out:
        for source in SOURCES:
            try:
                results.append(audit_source(source, args.store, args.baseline, out))
            except (OSError, ValueError, KeyError, TypeError) as error:
                results.append(dict(source=source, complete=False, error=str(error)))
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if all(result["complete"] for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
