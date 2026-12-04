"""Expose publisher-linked PDF transcriptions as dated source pieces in the reader."""
import hashlib
from datetime import datetime
from pathlib import Path


def append_published_pieces(doc, receipt, archive):
    articles = doc["articles"]
    existing = {item["number"]: item for item in articles if isinstance(item, dict)}
    for asset in receipt["assets"]:
        if "filename" not in asset:
            continue
        if (asset["uid"] != doc["id"] or asset["publisher_page"] != doc["source_url"]
                or asset["publisher_page_sha256"] != receipt.get("publisher_page_sha256")):
            continue
        filename = asset["filename"]
        if Path(filename).name != filename:
            raise ValueError("Unexpected annex archive path")
        text_bytes = (archive / filename).with_suffix(".txt").read_bytes()
        if hashlib.sha256(text_bytes).hexdigest() != asset["text_sha256"]:
            raise ValueError("Changed CVM annex transcription")
        text = text_bytes.decode("utf-8")
        if not text.strip():
            continue
        key = "anexo-publicado-" + hashlib.sha256(asset["url"].encode()).hexdigest()[:16]
        observed = datetime.fromisoformat(asset["capture_time"])
        if observed > datetime.fromisoformat(doc.get("last_source_observation", doc["fetched_at"])):
            doc["last_source_observation"] = asset["capture_time"]
        day = observed.date().isoformat()
        piece = dict(number=key, title_path=f"Transcrição do PDF publicado · {asset['label']}", source_url=asset["url"],
                     source_sha256=asset["sha256"], transcription_sha256=asset["text_sha256"],
                     history="unavailable", text=text, versions=[dict(
                         text=text, effective_from=day, effective_to=None, status="unknown",
                         evidence="publication", amended_by=None)])
        if key in existing:
            if existing[key] != piece:
                raise ValueError("Conflicting CVM annex source piece")
            continue
        articles.append(piece)
        existing[key] = piece
