"""Recover independently reviewed historical ALESP HTML in an isolated Q2 candidate."""
import argparse
import hashlib
import json
import re
from itertools import groupby
from pathlib import Path

import jsonschema

from overlay.ci.q2_sp_inline import ROOT, checked_source
from overlay.ci.state_capture_replay import read_capture
from overlay.ci.state_recovery import new_output, write_candidate
from overlay.ci.state_recovery_coverage import audit_candidate
from overlay.ingest.parsers.sp_estadual.assets import asset_path, asset_urls, media_type
from overlay.ingest.parsers.sp_estadual.normalize import ActBody, decode_html

EVIDENCE = ROOT / "overlay/inventories/sp_estadual/q2-139049-evidence.json"
ARTICLE = re.compile(r"^Art(?:\.|igo) (?:(\d+)\.?[º°]?\s*-|([úu]nico)\.)")


def extract(raw, evidence=None):
    if evidence is None:
        evidence = json.loads(EVIDENCE.read_bytes())
    act = ActBody()
    act.feed(decode_html(raw))
    images = evidence.get("attachments", [])
    if (not act.complete or act.ambiguous or bool(act.attachments) != bool(images)
            or (images and asset_urls(raw, evidence["capture"]["url"]) != [image["url"] for image in images])
            or " ".join("".join(act.heading).split()) != evidence["heading"]):
        raise ValueError("Unexpected reviewed law heading or source structure")
    lines = [" ".join(line.split()) for line in "".join(act.body).splitlines() if line.strip()]
    if evidence.get("body_heading") and (not lines or lines[0] != evidence["body_heading"]):
        raise ValueError("Unexpected heading in the reviewed law body")
    closure = next((i for i, line in enumerate(lines) if line.startswith(evidence["closure_prefix"])), None)
    if closure is None:
        raise ValueError("Missing reviewed enactment closure")
    closing = lines[closure:]
    if evidence["signature"] not in closing or evidence["publication"] not in closing:
        raise ValueError("Signature or publication statement differs from the review")
    articles = []
    continuation = evidence.get("continuation_prefix")
    list_articles = set(evidence.get("numbered_list_articles", []))
    for line in lines[:closure]:
        if marker := ARTICLE.match(line):
            articles.append({"number": marker[1] or "único", "text": line, "history": "unavailable"})
        elif articles and (line.startswith(("§ ", "Parágrafo único -"))
                           or (continuation and line.startswith(continuation))
                           or articles[-1]["number"] in list_articles):
            articles[-1]["text"] += "\n" + line
        elif articles and line != evidence.get("unnumbered_tail"):
            raise ValueError("Unclassified operative paragraph in reviewed edition")
    if [article["number"] for article in articles] != evidence["articles"]:
        raise ValueError("Article sequence differs from the review")
    text = "\n".join(lines)
    if images:
        rows = evidence["rows"]
        if (evidence.get("transcription_status") != "visually_verified"
                or sorted({row["image_sequence"] for row in rows}) != list(range(1, len(images) + 1))
                or [row["image_sequence"] for row in rows] != sorted(row["image_sequence"] for row in rows)):
            raise ValueError("Reviewed table rows do not follow the official image order")
        table = []
        for group, entries in groupby(rows, key=lambda row: row["group"]):
            if group:
                table.append(group)
            for row in entries:
                ordinal = f'{row["ordinal"]} — ' if row["ordinal"] else ""
                currency = 'Cr$ ' if evidence["currency"] == "Cr$" else ""
                table.append(f'{ordinal}{row["label"]} — {currency}{row["amount"]}')
        anchor = evidence["insertion_anchor"]
        supplement = "\n".join(table)
        if text.count(anchor) != 1:
            raise ValueError("Reviewed table insertion point is not unique")
        text = text.replace(anchor, anchor + "\n" + supplement, 1)
        if evidence["article"] == "anexo":
            articles.append({"number": "anexo", "text": anchor + "\n" + supplement, "history": "unavailable"})
        else:
            article, = [article for article in articles if article["number"] == evidence["article"]]
            if article["text"].count(anchor) != 1:
                raise ValueError("Reviewed table insertion point is not in its named article")
            article["text"] = article["text"].replace(anchor, anchor + "\n" + supplement, 1)
    return text, articles


def restore(base, evidence, archive):
    if any(base[k] != evidence[k] for k in ("id_norma", "date", "number")) or (
        base["source_id"], base["doc_type"], base["availability"]
    ) != ("sp_estadual", "lei", "metadata_only"):
        raise ValueError("Candidate does not match the reviewed ALESP inventory row")
    receipt = base["official_body_capture"]
    source = evidence["capture"]
    if receipt["url"] != source["url"]:
        raise ValueError("The reviewed body does not match the official archive URL")
    digest = receipt["sha256"]
    raw = read_capture(archive / "blobs" / digest[:2] / (digest + ".gz"), digest)
    text, articles = extract(raw, evidence)
    if (text, articles) != extract(checked_source(ROOT, source), evidence):
        raise ValueError("Preserved archive differs from the newly verified official edition")
    attachments = []
    for index, image in enumerate(evidence.get("attachments", []), 1):
        url = image["url"]
        archived = asset_path(url)
        payload = read_capture(archive / archived, image["sha256"])
        if payload != checked_source(ROOT, image) or media_type(payload, url) != "image/jpeg":
            raise ValueError("Archived image differs from the reviewed JPEG")
        attachments.append({"url": url, "file": str(archived), "sha256": image["sha256"],
                            "retrieved_at": image["retrieved_at"], "sequence": index,
                            "media_type": "image/jpeg", "status": "transcribed",
                            "extraction_method": "reviewed_transcription"})
    return {
        **base, **({"attachment_captures": attachments} if attachments else {}), "text": text, "articles": articles, "availability": "full_text",
        "source_url": receipt["url"], "fetched_at": receipt["retrieved_at"],
        "acquisition_status": "verified",
        "extraction_method": "reviewed_html_with_tables" if attachments else "reviewed_provincial_html",
        "publication_date": evidence["publication_date"], "printed_signature_date": evidence["date"],
        "capture": {"sha256": digest, "media_type": "text/html",
                    "retrieved_at": receipt["retrieved_at"], "role": "original_text"},
        "status_evidence": {"source_url": base["source_url"], "capture": base["capture"],
                            "title": base["title"]},
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--evidence", type=Path, default=EVIDENCE)
    args = cli.parse_args()
    records = json.loads(args.evidence.read_bytes())
    if isinstance(records, dict):
        records = [records]
    evidence = {row["id_norma"]: row for row in records}
    if not evidence or len(evidence) != len(records):
        raise ValueError("Review evidence must identify distinct ALESP rows")
    matches = {}
    with args.baseline.open("rb") as stream:
        for line in stream:
            row = json.loads(line)
            key = row["id_norma"]
            if key in evidence:
                if key in matches:
                    raise ValueError("Duplicate reviewed ALESP row in the baseline")
                matches[key] = row
    if matches.keys() != evidence.keys():
        raise ValueError("The baseline is missing a reviewed ALESP row")
    schema = json.loads((ROOT / "overlay/contracts/normalized-document.schema.json").read_bytes())
    replacements = {key: restore(row, evidence[key], args.archive) for key, row in matches.items()}
    for replacement in replacements.values():
        jsonschema.validate(replacement, schema)
    output = new_output(args.output, [args.baseline.parent, ROOT])
    candidate = output / "sp_estadual.jsonl"
    with (output / "original-row.jsonl").open("xb") as prior:
        verified = write_candidate(args.baseline, candidate, replacements, prior)
    report = audit_candidate(args.baseline, candidate, verified)
    report["reviewed_evidence_sha256"] = hashlib.sha256(args.evidence.read_bytes()).hexdigest()
    report["release_review"] = "pending"
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
