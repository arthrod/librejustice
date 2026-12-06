"""Segment annotated ALESP constitutions, keeping the publisher's deleted wording labelled."""
import re
from collections import Counter

from overlay.ingest.parsers.sp_estadual.alesp import _AlespHTMLParser

ARTICLE = re.compile(r"^Artigo\s+(\d+)(?:\.?[º°])?(?:-([A-Z])\b)?", re.I)
ADCT = "ATO DAS DISPOSIÇÕES CONSTITUCIONAIS TRANSITÓRIAS"


def _blocks(record):
    parser = _AlespHTMLParser(paragraph_breaks=True)
    parser.feed(record["text"])
    parser.close()
    return parser.blocks


def _wording(block):
    lines = []
    if block.struck_text:
        lines.append(f"[Texto riscado na edição] {block.struck_text}")
    if block.operative_text:
        lines.append(block.operative_text)
    return [*lines, *block.inline_editorial_notes]


def sp_body(record):
    return "\n".join(line for block in _blocks(record) for line in _wording(block))


def sp_articles(record):
    articles = {}
    unnamed = Counter()
    section = "main"
    key = None
    for block in _blocks(record):
        line = block.operative_text or block.struck_text
        if line.upper() == ADCT:
            section, key = "transitional", None
            continue
        if line.startswith("Sala das Sessões da Assembl") or block.tag.startswith("h"):
            key = None
            continue
        if match := ARTICLE.match(line):
            number, suffix = match.groups()
            key = section, number + ("-" + suffix.upper() if suffix else "")
        elif line.startswith("Artigo - "):
            if not (line.startswith("Artigo - Declarado") and key and key[1].startswith("sem número")):
                unnamed[section] += 1
                key = section, f"sem número ({unnamed[section]})"
        elif group := re.match(r"^Artigos (\d+)[º°]? a (\d+) -", line):
            key = section, f"{group[1]} a {group[2]}"
        if key:
            articles.setdefault(key, []).extend(_wording(block))
    return [{"section": section, "number": number, "text": "\n".join(lines)}
            for (section, number), lines in articles.items()]
