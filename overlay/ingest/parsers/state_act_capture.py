"""Replay an identified state-publisher act while verifying its capture receipt."""
import gzip
import hashlib
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse



class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {"br", "div", "td", "tr", "p"}:
            self.parts.append(" ")


def plain(fragment):
    parser = VisibleText()
    parser.feed(fragment)
    parser.close()
    return " ".join("".join(parser.parts).split())


def parse_capture(raw, manifest, host, locality, extract, *, metadata_only_reason=None):
    receipt = manifest["index_count_query"]["capture"]
    body = raw if isinstance(raw, bytes) else Path(raw).read_bytes()
    if body.startswith(b"\x1f\x8b"):
        body = gzip.decompress(body)
    digest = hashlib.sha256(body).hexdigest()
    if digest != receipt["sha256"]:
        raise ValueError("act digest differs from the publisher capture receipt")
    url = urlparse(receipt["url"])
    if url.scheme != "https" or url.hostname != host:
        raise ValueError("act source differs from the official publisher")
    title, number, date, articles, status, text = extract(body)
    if (not articles and not metadata_only_reason) or len({article["number"] for article in articles}) != len(articles):
        raise ValueError("missing or ambiguous article boundaries")
    return [{
        "id": f"urn:lex:br;{locality}:estadual:lei:{date};{number}",
        "source_id": manifest["source_id"], "jurisdiction": manifest["jurisdiction"],
        "doc_type": "lei", "number": number, "date": date, "title": title,
        "text": "" if metadata_only_reason else text,
        "articles": [] if metadata_only_reason else articles, "consolidated": False,
        "availability": "metadata_only" if metadata_only_reason else "full_text",
        **({"metadata_only_reason": metadata_only_reason} if metadata_only_reason else {}),
        "status": status, "licence": manifest["licence_note"], "source_url": receipt["url"],
        "fetched_at": receipt["fetched_at"], "schema_version": "1.1.0",
        "capture": {"sha256": digest, "media_type": "text/html", "role": "act_record",
                    "retrieved_at": receipt["fetched_at"]},
    }]
