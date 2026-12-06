"""Reconcile reviewed LegIn annex tables with exact publication and PDF captures."""
from functools import cache
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path

from .official_sources import _decode_publication


@cache
def reviewed(directory=Path(__file__).with_name("reviewed")):
    records = {}
    for path in sorted(directory.glob("camara-annex-*.json")):
        item = json.loads(path.read_bytes())
        if sha256(item["text"].encode()).hexdigest() != item["text_sha256"]:
            raise ValueError(f"reviewed annex transcript hash mismatch for {path.name}")
        if item["source_url"] in records:
            raise ValueError(f"duplicate reviewed annex {item['source_url']}")
        records[item["source_url"]] = item
    return records


class _TableRows(HTMLParser):
    """Keep empty cells and reject ambiguous row or column spans in compared rows."""
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif self.row is not None and tag in ("th", "td"):
            self.cell = []
            if any(k in ("colspan", "rowspan") and v != "1" for k, v in attrs):
                self.row.append(None)

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("th", "td") and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def _matches_inline(document, raw, entry):
    transcript = entry["text"]
    if not " ".join(document["text"].split()).endswith(" ".join(transcript.split())):
        return False
    expected = [line.split("\t") for line in transcript.splitlines() if "\t" in line]
    if not expected:
        return False
    tables = _TableRows()
    tables.feed(_decode_publication(raw))
    tables.close()
    return tables.rows[-len(expected):] == expected


def apply_reviewed(document, role, captures, raw=b"", *, registry=None):
    """Clear only an individually explained catalogue gap on a pinned edition."""
    gaps = document.get("publication_gaps", [])
    for gap in list(gaps):
        url = gap.get("url")
        if gap.get("reason") != "catalogue_annex_requires_verification" or url not in captures:
            continue
        entry = (reviewed() if registry is None else registry).get(url)
        if not entry or captures[url]["sha256"] != entry["sha256"]:
            continue
        if document["capture"]["sha256"] != entry[role + "_sha256"]:
            continue
        text = entry["text"]
        if _matches_inline(document, raw, entry):
            mode = "verified_inline"
        elif role == "original" and entry["heading"] not in document["text"].splitlines():
            mode = "supplemented"
            document["text"] += "\n\n" + text
            document["articles"].append({
                "number": f"anexo-fonte-{len(document.get('annex_evidence', [])) + 1}", "text": text,
                "source_url": url, "source_sha256": entry["sha256"], "source_pages": entry["pages"],
                "history": "unavailable",
            })
        else:
            continue
        document.setdefault("annex_evidence", []).append({
            "source_url": url, "sha256": entry["sha256"], "pages": entry["pages"], "mode": mode,
            "transcription_sha256": sha256(text.encode()).hexdigest(),
        })
        gaps.remove(gap)
    if document.get("annex_evidence") and not gaps:
        document.pop("publication_gaps", None)
        document["availability"] = "full_text"
    return document
