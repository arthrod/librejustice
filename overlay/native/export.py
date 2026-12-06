"""Export cumulative normalized JSONL inputs to a new native state directory."""

import argparse
import gzip
import hashlib
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from overlay.loader.corpus import VALIDATOR, corpus_document


ORIGINALS = Path(__file__).with_name("originals")
ORIGINAL_CATALOGUE = json.loads((ORIGINALS / "catalogue.json").read_bytes())


def original_publication_pieces(record, evidence):
    from overlay.ingest.parsers.federal.official_sources import extract_articles_from_html

    raw = gzip.decompress((ORIGINALS / evidence["file"]).read_bytes())
    if hashlib.sha256(raw).hexdigest() != evidence["sha256"]:
        raise ValueError(f"Original publication hash mismatch for {record['id']}")
    # Câmara uses repeated line breaks between acts' articles and paragraphs.
    html = re.sub(r"(?:<br\s*/?>\s*){2,}", "<p>", raw.decode(), flags=re.I)
    _, articles = extract_articles_from_html(html)
    for number in evidence["articles"]:
        [article] = [a for a in articles if a["number"] == number]
        published = evidence["publication_date"]
        note = (f"Publicação original de {published}. A vigência desta redação "
                "na data consultada não foi verificada.")
        if commencement := record.get("commencement_date"):
            note += f" Início de vigência do ato: {commencement}."
        yield {
            "num": f"Art. {number} (publicação original)", "num_key": f"jl-original-{number}",
            "nota": note,
            "versions": [{"status": "unknown", "date_debut": published, "source_asof": published,
                          "source_url": evidence["source_url"], "texte": article["text"]}],
        }


def native_document(record):
    doc = corpus_document(record)
    # Segmentation can omit preambles, signatures, annexes and line breaks.
    # Preserve the undivided observed text as its own addressable piece.
    if record["articles"] and record["text"]:
        body = corpus_document({**record, "articles": []})["articles"][0]
        body["num_key"] = "jl-source-body"
        if any(a.get("num_key", a["num"]) == body["num_key"] for a in doc["articles"]):
            raise ValueError(f"reserved source body key in {record['id']}")
        doc["articles"].append(body)
    if evidence := ORIGINAL_CATALOGUE.get(record["id"]):
        doc["articles"].extend(original_publication_pieces(record, evidence))
    return doc


def export(paths, state):
    dest = state / "ingest/corpus"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise ValueError("use an empty state directory for each generation")
    counts = Counter()
    with TemporaryDirectory(dir=dest.parent) as temp:
        staged = Path(temp) / "corpus"
        staged.mkdir()
        with sqlite3.connect(Path(temp) / "seen") as db:
            db.execute("CREATE TABLE seen(id TEXT PRIMARY KEY, digest TEXT)")
            for path in paths:
                with path.open(encoding="utf-8") as rows:
                    for line in rows:
                        record = json.loads(line)
                        availability = record.get("availability", "full_text")
                        counts[record["source_id"], availability] += 1
                        if availability == "metadata_only":
                            continue
                        VALIDATOR.validate(record)
                        uid = record["id"]
                        digest = hashlib.sha256(
                            json.dumps(record, sort_keys=True).encode()
                        ).hexdigest()
                        previous = db.execute(
                            "SELECT digest FROM seen WHERE id=?", (uid,)
                        ).fetchone()
                        if previous:
                            if previous[0] == digest:
                                continue
                            # Different snapshots are both source evidence. Never silently
                            # replace a richer observation with a partial update.
                            raise ValueError(
                                f"conflicting observations require reconciliation: {uid}"
                            )
                        db.execute("INSERT INTO seen VALUES(?,?)", (uid, digest))
                        filename = hashlib.sha256(uid.encode()).hexdigest() + ".json"
                        (staged / filename).write_text(
                            json.dumps(native_document(record), ensure_ascii=False)
                        )
        staged.rename(dest)
    return {"/".join(k): v for k, v in sorted(counts.items())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("inputs", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps(export(args.inputs, args.state)))
