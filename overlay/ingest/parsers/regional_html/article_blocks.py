"""Group official HTML text blocks with the shared statutory article grammar."""

from overlay.ingest.parsers.statutory_articles import (
    ALESP,
    append_paragraph,
    classify_heading,
    start_article,
)


def article_blocks(blocks: list[str], expected: list[str]) -> list[dict]:
    articles = []
    headings = []
    in_heading = False
    for block in blocks:
        number = ALESP.match_article_start(block)
        if number:
            articles.append(start_article(number, block, headings))
            in_heading = False
        elif heading := classify_heading(block):
            ALESP.push_heading(headings, block, heading)
            in_heading = True
        elif articles and not in_heading:
            append_paragraph(articles[-1], block)
    if [item["number"] for item in articles] != expected:
        raise ValueError("article sequence differs from the reviewed capture")
    return articles
