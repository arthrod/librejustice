"""ALESC's published act includes the annex table after the signature."""

from .article_blocks import article_blocks
from .body import body_lines


def extract(content: bytes) -> dict:
    lines = body_lines(content, encoding="utf-8", tabular=True)
    title = "LEI Nº 18.969, DE 8 DE JULHO DE 2024"
    if not lines or lines[0] != title or "DOE: 22.304-A, de 09/07/24" not in lines:
        raise ValueError("Unexpected ALESC act or gazette issue")
    closing = lines.index("Florianópolis, 8 de julho de 2024.")
    articles = article_blocks(lines[:closing], ["1", "2", "3"])
    annex = lines[lines.index("ANEXO ÚNICO", closing) :]
    if (
        " | NAVEGANTES | LEIS" not in annex
        or " | Associação Esportiva Sócio Cultural Navegantes que Ginga pela Vida | "
        not in annex
        or annex[-1] != "” (NR)"
    ):
        raise ValueError("Incomplete ALESC articles or annex table")
    return {
        "number": "18969",
        "date": "2024-07-08",
        "publication_date": "2024-07-09",
        "title": title,
        "articles": articles,
        "text": "\n".join(lines),
    }
