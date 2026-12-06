"""Extract article witnesses from the retained body of a constitutional edition."""

import re


# SC's layout adds a private-font reference before the heading of main art. 52.
_HEADING = re.compile(
    r"^\s*(?:31F31F31F\s+)?Art(?:igo)?\.?\s*(\d+)(?:\.?[º°o])?"
    r"(-[A-Z]+)?(?=[.\s\uf02a–—-]|$)"
)
_GROUP_NOTE = re.compile(r"^\s*Artigos (\d+(?:, \d+)* e \d+) - ")

_STRUCTURE = re.compile(r"(?:título|capítulo|seção|subseção) (?:[IVXLCDM]+|únic[oa])", re.I)
_CAPTION = re.compile(r"(?:D[aeo]s?|Disposiç(?:ões|ão))\s+[^.;:§\d]*", re.I)
_PAGE_NUMBER = re.compile(r"(?:-\s*)?[0-9]+(?:\s*-)?")

def _article_text(body: list[str]) -> str:
    # Trim only trailing organizational labels and captions. Notes or clause
    # markers after a heading make its scope ambiguous, so retain those lines.
    end = len(body)
    for index in range(len(body) - 1, 0, -1):
        line = body[index].strip()
        if _STRUCTURE.fullmatch(line):
            end = index
        elif line and not (_CAPTION.fullmatch(line) or _PAGE_NUMBER.fullmatch(line)
                           or (line.isupper() and re.fullmatch(r"[A-ZÀ-Ü ,–-]+", line))):
            break
    if end < len(body):
        while end and (not body[end - 1].strip() or _PAGE_NUMBER.fullmatch(body[end - 1].strip())):
            end -= 1
    return "\n".join(body[:end]).strip()


def _section_articles(lines: list[str], last_number: int, section: str) -> list[dict]:
    bodies: dict[str, list[str]] = {}
    highest = 0
    label = ""
    older = {}
    for i, line in enumerate(lines):
        # MG groups invalidated articles, then prints their earlier wording together.
        # Retain the publisher's shared notice with each affected text.
        if i and line.strip() == "Redação anterior:" and (group := _GROUP_NOTE.match(lines[i - 1])):
            older = dict.fromkeys(re.findall(r"\d+", group[1]), [lines[i - 1], line])
        heading = _HEADING.match(line)
        if heading:
            base = int(heading[1])
            number = heading[1] + (heading[2] or "")
            if number in older:
                label = number
                if bodies[label][-2:] != older[number]:
                    bodies[label].extend(older[number])
                del older[number]
            elif base == highest or (base == highest + 1 and not heading[2]):
                # Unrelated numbers inside quotations or editorial notes stay in
                # their surrounding article. Only a base heading advances the series.
                label = number
                highest = base
        if label:
            bodies.setdefault(label, []).append(line)
    if highest != last_number:
        raise ValueError(f"{section} heading sequence stops at {highest}, expected {last_number}")
    return [
        {"section": section, "number": number, "text": _article_text(body)}
        for number, body in bodies.items()
    ]


def edition_articles(record: dict) -> list[dict]:
    """Keep annotations and parallel wordings together under their printed number."""
    representation = record["representation"], record["retained_scope"]
    if representation == ("publisher_html", "whole_file") and record["uf"] == "SP":
        from overlay.ingest.constitution_sp_articles import sp_articles
        return sp_articles(record)
    if representation not in {("pdf_layout_text", "whole_file"), ("html_text", "organic_law_body")}:
        return []
    sections = record.get("article_sections", {})
    if set(sections) != {"main", "transitional"}:
        return []
    # Receipt coordinates count LF only. Poppler also inserts form feeds within lines.
    lines = record["text"].split("\n")
    articles = []
    previous_end = 0
    for section in ("main", "transitional"):
        bounds = sections[section]
        start, end = bounds["from_line"], bounds["through_line"]
        if not (previous_end < start <= end <= len(lines) and bounds["first"] == 1 and bounds["last"] >= 1):
            raise ValueError(f"Invalid {section} article range for {record['edition']}")
        articles.extend(_section_articles(lines[start - 1:end], bounds["last"], section))
        previous_end = end
    return articles
