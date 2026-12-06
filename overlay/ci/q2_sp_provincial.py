"""Recover the verified number-only provincial edition used in the São Paulo Q2 draw."""
import argparse
import hashlib
import json
import re
from pathlib import Path

import jsonschema

from overlay.ci.q2_sp_inline import ROOT, checked_source
from overlay.ci.state_capture_replay import read_capture
from overlay.ci.state_recovery import new_output, write_candidate
from overlay.ci.state_recovery_coverage import audit_candidate
from overlay.ingest.parsers.sp_estadual.normalize import ActBody, decode_html

EVIDENCE = ROOT / "overlay/inventories/sp_estadual/q2-139049-evidence.json"
ARTICLE = re.compile(r"^Art\. (\d+)\.º\s*-")


def extract(raw):
    act = ActBody()
    act.feed(decode_html(raw))
    if (not act.complete or act.attachments or act.ambiguous
            or " ".join("".join(act.heading).split()) != "N. 69"):
        raise ValueError("Unexpected provincial law heading or source structure")
    lines = [" ".join(line.split()) for line in "".join(act.body).splitlines() if line.strip()]
    closure = next((i for i, line in enumerate(lines) if line.startswith("Mando, portanto,")), None)
    if closure is None:
        raise ValueError("Missing provincial enactment closure")
    closing = "\n".join(lines[closure:])
    if ("Dada no Palacio do Governo de S. Paulo, aos vinte dias do mez de Abril do anno de mil oitocentos setenta e tres." not in closing
            or "Publicada na Secretaria do Governo de S.Paulo, aos vinte dias do mez de Abril de mil oitocentos setenta e tres." not in closing):
        raise ValueError("Provincial signature or publication date differs from the review")
    articles = []
    for line in lines[:closure]:
        if marker := ARTICLE.match(line):
            articles.append({"number": marker[1], "text": line, "history": "unavailable"})
        elif articles and line.startswith("§ "):
            articles[-1]["text"] += "\n" + line
        elif articles:
            raise ValueError("Unclassified provincial operative paragraph")
    if [article["number"] for article in articles] != list(map(str, range(1, 10))):
        raise ValueError("Provincial article sequence differs from the review")
    return "\n".join(lines), articles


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
    text, articles = extract(raw)
    if (text, articles) != extract(checked_source(ROOT, source)):
        raise ValueError("Preserved archive differs from the newly verified official edition")
    return {
        **base, "text": text, "articles": articles, "availability": "full_text",
        "source_url": receipt["url"], "fetched_at": receipt["retrieved_at"],
        "acquisition_status": "verified", "extraction_method": "reviewed_provincial_html",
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
    args = cli.parse_args()
    evidence = json.loads(EVIDENCE.read_bytes())
    key = evidence["id_norma"]
    with args.baseline.open("rb") as stream:
        matches = [row for line in stream if (row := json.loads(line))["id_norma"] == key]
    if len(matches) != 1:
        raise ValueError("The baseline must contain exactly one reviewed ALESP row")
    replacement = restore(matches[0], evidence, args.archive)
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
