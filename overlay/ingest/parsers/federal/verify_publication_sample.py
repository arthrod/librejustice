"""Replay a deterministic sample of pinned federal publications without network access."""
import argparse
from collections import Counter
import hashlib
from html import unescape
import json
from pathlib import Path
import re

from . import official_sources as sources


def digest(data):
    return hashlib.sha256(data).hexdigest()


def visible_characters(document):
    """Independent character-stream check for the sampled publishers' HTML."""
    document = re.sub(r"<!--.*?-->", "", document, flags=re.S)
    document = re.sub(
        r"<(head|script|style|noscript|strike|del|s|nav|header|footer)\b[^>]*>.*?</\1\s*>",
        "", document, flags=re.I | re.S,
    )
    return re.sub(r"\s+", "", unescape(re.sub(r"</?[a-zA-Z!][^>]*>", "", document)))


def verify_visible_body(body, embedded, text, articles, urn, *, statutory_heading=None):
    """Check retained text against the independently stripped publisher character stream."""
    expected = visible_characters(body)
    actual = re.sub(r"\s+", "", text)
    if not embedded and statutory_heading:
        # A preamble may cite another fully dated act. Anchor at the heading
        # already checked against the publication's frozen act identity.
        start = expected.find(re.sub(r"\s+", "", statutory_heading))
        if start < 0:
            raise ValueError(f"Missing statutory heading in capture for {urn}")
        expected = expected[start:]
    elif not embedded:
        # Locate the statutory title independently on single-root pages.
        start = expected.find(re.sub(r"\s+", "", articles[0]["text"].splitlines()[0]))
        if start < 0:
            raise ValueError(f"Missing first article in capture for {urn}")
        headings = list(re.finditer(
            r"(?:LEI(?:COMPLEMENTAR|DELEGADA)?|DECRETO(?:-LEI|LEGISLATIVO)?|MEDIDAPROVISÓRIA|"
            r"EMENDACONSTITUCIONAL)N[ºO°]?[\d.]+(?:-[A-Z]+)?,DE\d{1,2}[ºO°]?DE[A-ZÇ]+DE\d{4}",
            expected[:start], re.I,
        ))
        expected = expected[headings[-1].start() if headings else start:]
    if actual != expected:
        raise ValueError(f"Visible publication text differs for {urn}")


def verify(store, cache, size):
    with store.open() as stream:
        records = {doc["id"]: doc for doc in map(json.loads, stream)}
    if not 0 < size <= len(records):
        raise ValueError("Sample size exceeds inventory or is not positive")
    buckets, reasons, kinds, structures = Counter(), Counter(), Counter(), Counter()
    for urn in sorted(records, key=lambda key: digest(key.encode()))[:size]:
        doc = records[urn]
        url = doc["source_url"]
        senate = re.fullmatch(r"https://legis\.senado\.leg\.br/norma/(\d+)/publicacao/(\d+)", url)
        filename = ("senado_pub_%s_%s.html" % senate.groups() if senate
                    else f"camara_{digest(url.encode())[:16]}.html")
        raw = (cache / filename).read_bytes()
        if digest(raw) != doc["capture"]["sha256"]:
            raise ValueError(f"Capture digest mismatch for {urn}")
        html = sources._decode_publication(raw)
        text, articles = sources.extract_articles_from_html(html)
        gaps = sources._publication_gaps(html, text, articles)
        bucket = "metadata_only" if gaps else "full_text"
        buckets[bucket] += 1
        reasons.update({gap["reason"] for gap in gaps})
        kinds[doc["doc_type"]] += 1
        body, embedded = sources._publication_body(html)
        structures["tables"] += bool(re.search(r"<table\b", body, re.I))
        structures["annex_mentions"] += bool(re.search(r"\bANEXO\b", text, re.I))
        structures["parentheticals"] += "(" in text
        if not gaps:
            verify_visible_body(body, embedded, text, articles, urn)
    return dict(buckets=buckets, gap_reasons=reasons, types=kinds, structures=structures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--size", type=int, default=400)
    args = parser.parse_args()
    print(json.dumps(verify(args.store, args.cache, args.size), indent=2))
