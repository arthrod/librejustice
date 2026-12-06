"""Read the law embedded in SEF/MG's Word HTML export."""

from overlay.ingest.parsers.commencement import publication_clause
from overlay.ingest.parsers.statutory_articles import (
    ALESP,
    append_paragraph,
    start_article,
)

from .blocks import read_blocks


def extract(content: bytes) -> dict:
    blocks = read_blocks(content.decode("cp1252"), "class", "WordSection1")
    lines = [b.text for b in blocks]
    title = "LEI Nº 25.087, DE 23 DE DEZEMBRO DE 2024"
    if lines[0] != title + " (MG de 24/12/2024)" or lines[-1] != "ROMEU ZEMA NETO":
        raise ValueError("missing MG law heading, gazette date or signature")
    if not lines[-2].startswith("Belo Horizonte, aos 23 de dezembro de 2024;"):
        raise ValueError("MG signature date disagrees with heading")
    articles = []
    for line in lines[1:-2]:
        number = ALESP.match_article_start(line)
        if number:
            articles.append(start_article(number, line, []))
        elif articles:
            append_paragraph(articles[-1], line)
    if [a["number"] for a in articles] != ["1", "2"]:
        raise ValueError("incomplete MG articles")
    return {
        **publication_clause(articles, "2024-12-24"),
        "number": "25087",
        "date": "2024-12-23",
        "publication_date": "2024-12-24",
        "title": title,
        "text": "\n".join(lines),
        "articles": articles,
    }
