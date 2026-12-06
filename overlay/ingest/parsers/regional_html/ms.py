"""Domino statute with a signed primary act and six independently numbered regulations."""

from ..statutory_articles import (
    FEDERAL,
    append_paragraph,
    classify_heading,
    start_article,
)
from .body import body_lines


def extract(content: bytes) -> dict:
    lines = body_lines(content, encoding="cp1252")
    title = "LEI Nº 6.278, DE 16 DE JULHO DE 2024."
    start = lines.index(title)
    gazette = "Publicada no Diário Oficial nº 11.558 - Edição Extra, de 17 de julho de 2024, páginas 2 a 61."
    if gazette not in lines or "ESTADO DE MATO GROSSO DO SUL" not in lines[:start]:
        raise ValueError("Unexpected MS gazette or jurisdiction")
    closing = lines.index("Campo Grande, 16 de julho de 2024.", start)
    articles = []
    headings = []
    heading_caption = False
    for line in lines[start:closing]:
        if number := FEDERAL.match_article_start(line):
            articles.append(start_article(number, line, headings))
            heading_caption = False
        elif heading := classify_heading(line):
            FEDERAL.push_heading(headings, line, heading)
            heading_caption = True
        elif heading_caption:
            rank, kind, name = headings[-1]
            headings[-1] = rank, kind, f"{name} — {line}"
            heading_caption = False
        elif articles:
            append_paragraph(articles[-1], line)
    annex_start = lines.index("ANEXO DA LEI Nº 6.278, DE 16 DE JULHO DE 2024.", closing)
    regulations = [s for s in lines[annex_start:] if s.startswith("REGULAMENTO ")]
    if (
        [a["number"] for a in articles] != [str(i) for i in range(1, 306)]
        or regulations
        != [f"REGULAMENTO {r}" for r in ("I", "II", "III", "IV", "V", "VI")]
        or lines[-1]
        != "Art. 8º Este regulamento entrará em vigor na data de sua publicação."
    ):
        raise ValueError("Incomplete MS statute or regulations")
    return {
        "number": "6278",
        "date": "2024-07-16",
        "publication_date": "2024-07-17",
        "title": title,
        "articles": articles,
        "text": "\n".join(lines[start:]),
    }
