"""Build the issue 588 federal pilot candidate and its per-act evidence ledger offline."""
import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

import yaml

from .legalize_br import iter_tarball_records

BASELINE_SHA256 = "93d3867a8a50362040c09398b6887d3481901a7acd1a690a2b73ae2c500c4765"
ARCHIVE = "legalize-br-e012e814c93a.tar.gz"
ARCHIVE_SHA256 = "0abaa2e47a444f7e56bc0b13335c80e080fc57ad1d2ee6f03fa9ac4fba55257f"
REPORT_FILES = ("ledger.jsonl", "summary.json")
MANIFEST = Path(__file__).resolve().parents[3] / "manifests/federal.yaml"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def line(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"


def origin(row):
    return row.get("discovery", {}).get("id", row["id"])


def check_identities(rows):
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("duplicate canonical identity")
    if len({origin(r) for r in rows}) != len(rows):
        raise ValueError("duplicate originating identity")


def compare_reports(actual, expected):
    for name in REPORT_FILES:
        if digest(actual / name) != digest(expected / name):
            raise ValueError(f"Replay differs from reference {name}")


def validate_output(output, inputs):
    if output.exists() or output.is_symlink():
        raise ValueError(f"Output already exists: {output}")
    if any(output.resolve().is_relative_to(path.resolve()) for path in inputs):
        raise ValueError("Output must be outside all source directories")


def publish(output, build):
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        target = Path(staging) / "candidate"
        target.mkdir()
        build(target)
        target.rename(output)


def verify_origins(rows, cache):
    archive = cache / ARCHIVE
    if digest(archive) != ARCHIVE_SHA256:
        raise ValueError("discovery archive digest mismatch")
    manifest = yaml.safe_load(MANIFEST.read_text())
    core = set(manifest["core_set"])
    inventory = {row["id"]: row for row in iter_tarball_records(archive, manifest)}
    if {origin(row) for row in rows} != set(inventory) | core:
        raise ValueError("originating census differs from the archive and core set")
    for row in rows:
        if "discovery" not in row:
            if row["id"] not in core:
                raise ValueError("missing originating discovery record")
            continue
        record = row["discovery"]
        source = inventory[record["id"]]
        if (source["capture"]["sha256"], source["source_url"]) != (
            record["capture"]["sha256"], record["source_url"]
        ):
            raise ValueError(f"discovery capture mismatch for {row['id']}")
        if record["id"] != row["id"]:
            lookup = record["identity_lookup"]
            number = row["number"]
            path = cache / f"senado_numero_{number}.xml"
            if (digest(path) != lookup["sha256"] or lookup["url"] !=
                    f"https://legis.senado.leg.br/dadosabertos/legislacao/lista?numero={number}"):
                raise ValueError("unverified identity correction")
            expected = date.fromisoformat(row["date"]).strftime("%d/%m/%Y")
            matches = [n for n in ET.parse(path).findall("./documentos/documento")
                       if n.findtext("numero") == number and n.findtext("dataassinatura") == expected]
            if len(matches) != 1:
                raise ValueError("ambiguous or missing corrected identity")


def build(baseline, cache, archive, output):
    from .official_sources import _publication_body
    from .verify_publication_sample import verify_visible_body
    from .pilot_compare import compare_record, summarize_comparisons
    from .pilot_evidence import ANNEX_RECEIPTS_SHA256, apply_annex_evidence, load_annex_evidence, verify_annotations
    from .pilot_replay import publication_html, replay_record

    store = baseline / "federal.jsonl"
    if digest(store) != BASELINE_SHA256:
        raise ValueError("expected the verified issue 588 baseline")
    rows = list(map(json.loads, store.read_bytes().splitlines()))
    check_identities(rows)
    verify_origins(rows, cache)
    receipts = load_annex_evidence(archive)
    if set(receipts) != {row["id"] for row in rows}:
        raise ValueError("annex receipt universe differs from the baseline")

    comparisons = []
    coverage = Counter()
    used_pilot_html = set()
    publication_gates = {tier: Counter() for tier in "ABC"}
    statuses = Counter()
    annotation_counts = Counter()
    gap_reasons = Counter()
    reviewed_passages = 0
    documents_with_reviewed_passages = 0
    unique_assets = {field: set() for field in (
        "reviewed_asset_sha256", "presidency_pdf_sha256", "presidency_image_sha256", "unreviewed_ocr_source_sha256",
    )}
    with ((output / "federal.jsonl").open("w", encoding="utf8") as candidates,
          (output / "editions.jsonl").open("w", encoding="utf8") as versions,
          (output / "ledger.jsonl").open("w", encoding="utf8") as ledger):
        for base in sorted(rows, key=lambda r: r["id"]):
            doc, editions, evidence = replay_record(base, cache)
            if doc["id"] != base["id"] or origin(doc) != origin(base):
                raise ValueError("replay changed the originating or canonical identity")
            xml = (cache / evidence["detail"]["file"]).read_bytes()
            references = []
            for edition in editions:
                html = publication_html(edition, cache)
                primary = edition is doc
                annotation = verify_annotations(edition, html, xml, primary=primary)
                publication_bucket = edition["availability"]
                if primary:
                    published_text = doc["text"]
                    annex = apply_annex_evidence(doc, receipts[doc["id"]], archive, html)
                    if doc["availability"] == "full_text":
                        body, embedded = _publication_body(html)
                        verify_visible_body(body, embedded, published_text, doc["articles"], doc["id"])
                    statuses[annotation["verified_status"]] += 1
                    annotation_counts.update({field: annotation[field] for field in (
                        "xml_vides", "xml_publications", "visible_annotation_markers", "retained_annotation_markers",
                    )})
                    reviewed_passages += annex["reviewed_passages"]
                    documents_with_reviewed_passages += bool(annex["reviewed_passages"])
                    for field, hashes in unique_assets.items():
                        hashes.update(annex[field])
                    gap_reasons.update(annex["gap_reasons"])
                elif edition["availability"] == "full_text":
                    edition["availability"] = "metadata_only"
                    edition.setdefault("publication_gaps", []).append({"reason": "edition_annexes_unverified"})
                locator = edition["edition_capture"]
                if locator["collection"] == "pilot":
                    used_pilot_html.add(locator["file"])
                versions.write(line(edition))
                references.append({
                    "role": edition["edition_role"], "source_url": edition["source_url"],
                    "capture": edition["edition_capture"], "sha256": edition["capture"]["sha256"],
                    "primary": primary, "publication_bucket": publication_bucket,
                    "availability": edition["availability"], "article_rows": len(edition["articles"]),
                    "gaps": edition.get("publication_gaps", []), "annotations": annotation,
                })
            if sum(ref["primary"] for ref in references) != 1:
                raise ValueError("expected one primary edition per candidate")
            comparison = compare_record(base, doc, evidence["senate_type"])
            comparisons.append(comparison)
            primary_ref = next(ref for ref in references if ref["primary"])
            transition = primary_ref["publication_bucket"] + "->" + doc["availability"]
            publication_gates[comparison["tier"]][transition] += 1
            coverage.update({ref["role"] for ref in references})
            ledger.write(line({
                **comparison, "origin_id": origin(base), "discovery": base.get("discovery"),
                "replay": evidence, "annex": annex, "editions": references,
            }))
            candidates.write(line(doc))
    discovery_dates = sorted(r["date"] for r in rows if "discovery" in r)
    historical_dates = [day for day in discovery_dates if day.startswith("1988-")]
    summary = {
        "scope": "archived legalize-br federal discoveries and official core acts",
        "originating_records": len(rows), "archive_discoveries": sum("discovery" in r for r in rows),
        "core_records": sum("discovery" not in r for r in rows),
        "nationwide_denominator": None,
        "pilot_html_used": len(used_pilot_html),
        "unassigned_pilot_html": sorted({p.name for p in cache.glob("*.html")} - used_pilot_html),
        "archive_discovery_date_range": [discovery_dates[0], discovery_dates[-1]],
        "historical_1988_discoveries": {"count": len(historical_dates),
                                       "first": historical_dates[0], "last": historical_dates[-1]},
        "date_range": [min(r["date"] for r in rows), max(r["date"] for r in rows)],
        "canonical_act_years": dict(Counter(r["date"][:4] for r in rows)),
        "baseline_sha256": BASELINE_SHA256, "discovery_archive_sha256": ARCHIVE_SHA256,
        "annex_receipts_sha256": ANNEX_RECEIPTS_SHA256,
        "publication_to_annex_checked_by_tier": publication_gates,
        "primary_status": statuses, "primary_annotation_checks": annotation_counts,
        "primary_acts_with_gap": gap_reasons,
        "reviewed_passages": reviewed_passages, "acts_with_reviewed_passages": documents_with_reviewed_passages,
        "distinct_assets": {key: len(values) for key, values in unique_assets.items()},
        "distinct_acts_with_captured_edition_role": coverage,
        "comparisons": summarize_comparisons(comparisons),
        "sha256": {name: digest(output / name) for name in ("ledger.jsonl", "federal.jsonl", "editions.jsonl")},
    }
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "cache", "annex_archive", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--check", type=Path, help="compare to the committed ledger and summary")
    args = parser.parse_args()
    validate_output(args.output, [args.baseline, args.cache, args.annex_archive])

    def generate(directory):
        build(args.baseline, args.cache, args.annex_archive, directory)
        if args.check:
            compare_reports(directory, args.check)

    publish(args.output, generate)


if __name__ == "__main__":
    main()
