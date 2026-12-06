"""Draw the Q1 sample from a verified frozen ALESP inventory."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from overlay.ingest.parsers.sp_estadual.alesp import DEFAULT_ID_TIPO_MAP, _parse_xml_date
from overlay.ingest.parsers.sp_estadual.freeze import classify_tier
from overlay.ci.full_content import STATE_INVENTORY, records


def sample(rows, size, seed):
    """Guarantee stratum representation, then allocate by population per seat."""
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        identifier, tier, decade, kind = row
        rank = hashlib.sha256(f"{seed}/{identifier}".encode()).digest()
        groups[tier][decade, kind].append((rank, row))
    selected = []
    for tier, strata in sorted(groups.items()):
        if len(strata) > size:
            raise ValueError(f"Sample size too small for {tier} strata")
        allocation = dict.fromkeys(strata, 1)
        remaining = min(size, sum(map(len, strata.values()))) - len(strata)
        for _ in range(remaining):
            eligible = (key for key in strata if allocation[key] < len(strata[key]))
            key = max(eligible, key=lambda k: (len(strata[k]) / (allocation[k] + 1), k))
            allocation[key] += 1
        for key in sorted(strata):
            selected.extend(row for _, row in sorted(strata[key])[:allocation[key]])
    return selected


def _verified_rows(directory, summary):
    seen = set()
    with gzip.open(directory / "normas.xml.gz", "rb") as capture:
        if hashlib.file_digest(capture, "sha256").hexdigest() != summary["sha256"]:
            raise ValueError("Frozen inventory hash mismatch")
        capture.seek(0)
        for _, row in ET.iterparse(capture):
            if row.tag == "norma":
                identifier = (row.findtext("idNorma") or "").strip()
                if not identifier or identifier in seen:
                    raise ValueError("Missing or duplicate ALESP inventory identifier")
                seen.add(identifier)
                yield identifier, row
                row.clear()
    if len(seen) != summary["inventory_count"]:
        raise ValueError("ALESP inventory count mismatch")


def inventory_rows(directory, *, detail_urls=None):
    summary = json.loads((directory / "summary.json").read_text())
    rows = []
    for identifier, row in _verified_rows(directory, summary):
        date = _parse_xml_date(row.findtext("data"))
        decade = int(date[:4]) // 10 * 10 if date else 0
        kind = (row.findtext("idTipo") or "").strip()
        tier = classify_tier(kind, row.findtext("numero"))
        if detail_urls is not None:
            detail_urls[identifier] = row.findtext("urlFicha")
        rows.append((identifier, tier, decade, kind))
    return summary, rows


def comparison_catalogue(ids, inventory=STATE_INVENTORY):
    """Resolve sampled caption metadata, testing uniqueness across the whole inventory."""
    from overlay.ingest.parsers.sp_estadual.normalize import subject_key

    ids = set(ids)
    summary = json.loads((inventory / "summary.json").read_text())
    subjects, registrations = Counter(), Counter()
    selected = {}
    assembly = {"ato.do.presidente", "ato.da.mesa", "decisao.da.mesa"}
    for identifier, row in _verified_rows(inventory, summary):
        kind = DEFAULT_ID_TIPO_MAP.get(row.findtext("idTipo"))
        number = (row.findtext("numero") or "").strip()
        ementa = (row.findtext("ementa") or "").strip()
        subject = registration = None
        if number == "0" or kind in assembly:
            date = _parse_xml_date(row.findtext("data"))
            if date and kind and number == "0":
                folded = subject_key(ementa)
                if len(folded.split()) >= 8:
                    subject = (kind, date, folded)
                    subjects[subject] += 1
            if date and kind in assembly and number:
                registration = (kind, date[:4], number)
                registrations[registration] += 1
        if identifier in ids:
            data = dict(number=number, ementa=ementa,
                        complement=(row.findtext("complemento") or "").strip())
            selected[identifier] = (data, subject, registration)
    if selected.keys() != ids:
        raise ValueError("Sample identifiers absent from frozen inventory")
    return {
        identifier: dict(data, unique_subject=subjects[subject] == 1,
                         unique_registration=registrations[registration] == 1)
        for identifier, (data, subject, registration) in selected.items()
    }


def frozen_sample(snapshot: Path, inventory: Path = STATE_INVENTORY):
    """Join the existing Q1 draw by publisher ID without dropping gaps or redrawing."""
    detail_urls = {}
    summary, rows = inventory_rows(inventory, detail_urls=detail_urls)
    cohort = {
        identifier: {
            "id_norma": identifier, "tier": tier, "decade": decade, "id_tipo": kind,
            "inventory_url": detail_urls[identifier], "record": None,
        }
        for identifier, tier, decade, kind in sample(rows, 400, summary["sha256"])
    }
    for record in records(snapshot, "sp_estadual"):
        selected = cohort.get(str(record.get("id_norma", "")))
        if selected is not None:
            if selected["record"] is not None:
                raise ValueError(f"duplicate sampled id_norma {record['id_norma']} in snapshot")
            selected["record"] = record
    return list(cohort.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, default=STATE_INVENTORY)
    parser.add_argument("--snapshot", type=Path,
                        help="join the draw to sp_estadual.jsonl in this frozen snapshot")
    args = parser.parse_args()
    if args.snapshot:
        for row in frozen_sample(args.snapshot, args.inventory):
            print(json.dumps(row, ensure_ascii=False))
        return
    summary, rows = inventory_rows(args.inventory)
    for identifier, tier, decade, kind in sample(rows, 400, summary["sha256"]):
        print(json.dumps(dict(id_norma=identifier, tier=tier, decade=decade, id_tipo=kind)))


if __name__ == "__main__":
    main()
