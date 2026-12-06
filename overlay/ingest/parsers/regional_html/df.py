"""Replay the corrected SINJ-DF text and its provision-specific suspension notes."""

import re

from overlay.ingest.parsers.statutory_articles import (
    ALESP,
    append_paragraph,
    start_article,
)

from .blocks import read_blocks


def extract(content: bytes) -> dict:
    blocks = read_blocks(content.decode("utf-8-sig"), "id", "div_texto")
    lines = [b.text for b in blocks]
    title = "LEI Nº 7.586, DE 28 DE NOVEMBRO DE 2024"
    signature = "Brasília, 28 de novembro de 2024"
    if (
        lines[0] != title + " (*)"
        or signature not in lines
        or "IBANEIS ROCHA" not in lines
    ):
        raise ValueError("missing DF law heading or signature")
    if "29/11/2024" not in lines[-2] or "24/11/2026" not in lines[-1]:
        raise ValueError("missing original or corrected gazette reference")

    articles = []
    for i, block in enumerate(blocks[: lines.index(signature)]):
        link = block.attrs.get("linkname", "")
        label = re.fullmatch(r"art(\d+)(_replaced)?", link)
        if label:
            number = label[1]
            if label[2]:
                # The source strikes the entire provision. Retain its locator and
                # the publisher's notices without presenting struck words as law.
                if not block.attrs.get("replaced_by") or not block.text.startswith(
                    "(Artigo Suspenso(a)"
                ):
                    raise ValueError("unrecognized replaced DF article")
                article = start_article(number, f"Art. {number}º", [])
                article["editorial_notes"] = [block.text]
                lines[i] = f"{article['text']} {block.text}"
            else:
                if ALESP.match_article_start(block.text) != number:
                    raise ValueError("DF article anchor disagrees with visible article")
                article = start_article(number, block.text, [])
            articles.append(article)
        elif articles:
            if block.attrs.get("replaced_by"):
                locator = re.fullmatch(r"art(\d+)_par(\d+)_replaced", link)
                if (not locator or locator[1] != articles[-1]["number"]
                        or not block.text.startswith("(Parágrafo Suspenso(a)")):
                    raise ValueError("unrecognized replaced DF paragraph")
                paragraph = re.fullmatch(r"art(\d+)_par(\d+)_replaced", link)
                if not paragraph or paragraph[1] != articles[-1]["number"]:
                    raise ValueError("DF suspension has no matching paragraph locator")
                lines[i] = f"§ {paragraph[2]}º {block.text}"
                articles[-1].setdefault("editorial_notes", []).append(lines[i])
            else:
                append_paragraph(articles[-1], block.text)
    if [a["number"] for a in articles] != ["1", "2", "3", "4"]:
        raise ValueError("incomplete DF articles")
    return {
        "number": "7586",
        "date": "2024-11-28",
        "publication_date": "2024-11-29",
        "title": title,
        "text": "\n".join(lines),
        "articles": articles,
    }
