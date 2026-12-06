"""Replay ALERJ's ordinary-law text section and its explicit situation label."""
import re
from datetime import datetime

from overlay.ingest.parsers.state_act_capture import parse_capture, plain
from overlay.ingest.parsers.statutory_articles import ALESP, start_article


def extract(body):
    html = body.decode("cp1252")
    if "<title>Lei Ordinária</title>" not in html:
        raise ValueError("unsupported ALERJ document type")
    sections = re.split(r'<a\s+name="_Section[12]"\s*>', html, flags=re.I)
    if len(sections) != 3:
        raise ValueError("missing ALERJ text section boundary")
    header, section, _ = sections
    identity = re.search(r"Lei nº\s*(\d+)\s*/\s*(\d{4})", plain(header), re.I)
    act_date = re.search(r"Data da Lei\s*(\d{2}/\d{2}/\d{4})", plain(header), re.I)
    if not identity or not act_date:
        raise ValueError("missing ALERJ document identity")
    date = datetime.strptime(act_date[1], "%m/%d/%Y").date()
    if date.year != int(identity[2]):
        raise ValueError("conflicting ALERJ identity years")
    title = next((plain(fragment) for fragment in re.findall(r"<b>(.*?)</b>", section, re.I | re.S)
                  if re.match(r"^LEI\s+N[º°]", plain(fragment), re.I)), None)
    if not title or identity[1] != re.search(r"\d[\d.]*", title)[0].rstrip(".").replace(".", ""):
        raise ValueError("ALERJ text heading and catalog number disagree")

    situation = re.search(r"Texto da Lei\s*\[\s*([^\]]+?)\s*\]", plain(section), re.I)
    status = {"em vigor": "in_force", "revogada": "revoked"}.get(
        situation[1].casefold() if situation else "", "unknown")
    # The dateline precedes the governor's signature after the last provision.
    article_section = re.split(r'<div\b[^>]*>\s*(?:<font\b[^>]*>)?\s*Rio\s+de\s+Janeiro,\s*\d',
                               section, maxsplit=1, flags=re.I)
    if len(article_section) != 2:
        raise ValueError("unrecognized ALERJ signature boundary")
    content = article_section[0]
    markers = [(m, ALESP.match_article_start(plain(m[1]))) for m in
               re.finditer(r"<b>(.*?)</b>", content, re.I | re.S) if
               re.fullmatch(r"Art\.\s*[\d.]+[º°]?(?:-[A-Z]+)?", plain(m[1]), re.I)]
    articles = []
    for i, (match, number) in enumerate(markers):
        if not number:
            raise ValueError("unrecognized ALERJ article label")
        end = markers[i + 1][0].start() if i + 1 < len(markers) else len(content)
        articles.append(start_article(number, plain(content[match.start():end]), []))
    return title, identity[1], date.isoformat(), articles, status


def parse(raw_input, manifest):
    return parse_capture(raw_input, manifest, "alerjln1.alerj.rj.gov.br", "rio.de.janeiro", extract)
