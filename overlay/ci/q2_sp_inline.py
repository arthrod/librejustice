"""Build an isolated São Paulo Q2 candidate with the reviewed Law 3571 images."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

import jsonschema

from overlay.ci.state_capture_replay import read_capture
from overlay.ci.state_recovery import new_output, write_candidate
from overlay.ci.state_recovery_coverage import audit_candidate
from overlay.ingest.parsers.sp_estadual.assets import asset_path, asset_urls, media_type
from overlay.ingest.parsers.sp_estadual.normalize import normalize

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "overlay/inventories/sp_estadual/q2-37111-evidence.json"
INSERT_AFTER = "para o fim de:"


def checked_source(root, source):
    path = root / source["path"]
    raw = path.read_bytes()
    if path.suffix == ".gz":
        raw = gzip.decompress(raw)
    if hashlib.sha256(raw).hexdigest() != source["sha256"]:
        raise ValueError(f"Capture digest mismatch for {path}")
    return raw


def restore(root, base, evidence, archive=None):
    dates = evidence["dates"]
    if (base["id_norma"], base["date"], base["publication_date"], base["availability"]) != (
        evidence["id_norma"], dates["catalogue_act"], dates["catalogue_publication"], "metadata_only",
    ):
        raise ValueError("Candidate does not match the reviewed ALESP inventory row")
    main, *images = evidence["captures"]
    html = checked_source(root, main)
    if asset_urls(html, main["url"]) != [item["url"] for item in images]:
        raise ValueError("ALESP inline image order differs from the review")
    for item in images:
        if media_type(checked_source(root, item), item["url"]) != "image/jpeg":
            raise ValueError("The reviewed inline images must be JPEGs")

    review = evidence["transcription"]
    lines = ["I — " + review["item_i"], "II — " + review["item_ii"]]
    for payment in review["principal_installments"]:
        year, month, day = payment["date"].split("-")
        if (month, day) != ("07", "01"):
            raise ValueError("Installment date differs from the reviewed July 1 schedule")
        units, cents = divmod(payment["value_centavos"], 100)
        value = f"{units:,}".replace(",", ".")
        lines.append(f"Em 1º de julho de {year} — {review['currency']} {value},{cents:02d}")
    supplement = "\n".join(lines)
    result = normalize(base, html, main["url"], main["sha256"], main["retrieved_at"],
                       attachment_text=supplement)
    if archive is not None:
        body_claim = base["official_body_capture"]
        if body_claim["url"] != main["url"]:
            raise ValueError("Archived primary URL differs from the reviewed source")
        digest = body_claim["sha256"]
        prior_body = read_capture(archive / "blobs" / digest[:2] / (digest + ".gz"), digest)
        if asset_urls(prior_body, body_claim["url"]) != [item["url"] for item in images]:
            raise ValueError("Archived inline image order differs from the review")
        prior = normalize(base, prior_body, body_claim["url"], digest, body_claim["retrieved_at"],
                          attachment_text=supplement)
        if any(prior[key] != result[key] for key in ("text", "articles", "title")):
            raise ValueError("Archived primary differs from the reviewed operative text")
        for item in images:
            read_capture(archive / asset_path(item["url"]), item["sha256"])
        result = prior
    text, sep, tail = result["text"].rpartition("\n" + supplement)
    first = result["articles"][0]
    if (not sep or tail or text.count(INSERT_AFTER) != 1
            or first["number"] != review["parent_article"] or not first["text"].endswith(INSERT_AFTER)):
        raise ValueError("ALESP article insertion point differs from the reviewed source")
    result["text"] = text.replace(INSERT_AFTER, INSERT_AFTER + "\n" + supplement, 1)
    first["text"] += "\n" + supplement
    result["attachment_captures"] = [
        {
            "sequence": index, "url": source["url"], "file": str(asset_path(source["url"])),
            "sha256": source["sha256"], "retrieved_at": source["retrieved_at"],
            "status": "transcribed", "media_type": "image/jpeg",
            "extraction_method": "reviewed_transcription",
        }
        for index, source in enumerate(images, 1)
    ]
    result["acquisition_status"] = "verified"
    result["printed_signature_date"] = dates["printed_dateline"]
    result["publisher_edition_note"] = (
        "O cabeçalho e o cadastro datam a lei de 6 de novembro. "
        "O fecho impresso indica 8 de novembro e a linha de publicação indica 6 de novembro. "
        "O cadastro aponta o Diário Oficial de 8 de novembro de 1956, página 2."
    )
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    evidence = json.loads(EVIDENCE.read_bytes())
    key = evidence["id_norma"]
    with args.baseline.open("rb") as stream:
        matches = [row for line in stream if (row := json.loads(line))["id_norma"] == key]
    if len(matches) != 1:
        raise ValueError("The baseline must contain exactly one reviewed ALESP row")
    replacement = restore(ROOT, matches[0], evidence, args.archive)
    schema = json.loads((ROOT / "overlay/contracts/normalized-document.schema.json").read_bytes())
    jsonschema.validate(replacement, schema)
    output = new_output(args.output, [args.baseline.parent, ROOT])
    candidate = output / "sp_estadual.jsonl"
    with (output / "original-row.jsonl").open("xb") as prior:
        verified = write_candidate(args.baseline, candidate, {key: replacement}, prior)
    report = audit_candidate(args.baseline, candidate, verified)
    report["reviewed_evidence_sha256"] = hashlib.sha256(EVIDENCE.read_bytes()).hexdigest()
    report["release_review"] = "pending"
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
