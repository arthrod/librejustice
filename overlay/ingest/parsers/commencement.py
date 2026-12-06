"""Read an act's express publication commencement and any distinct retrospective date."""
from datetime import date
import re
import unicodedata


def folded(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold())
                   if not unicodedata.combining(c))


MONTHS = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()
PUBLICATION = re.compile(
    r"(?:artigo|art\.?)\s*\d+(?:\.?[º°o])?\s*[.\-–—]?\s*"
    r"(?:esta|este)\s+(?:lei(?: complementar)?|decreto(?:-lei)?|resolucao)\s+"
    r"entra(?:ra)? em vigor na data (?:de sua|da) publicacao"
    r"(?:,?\s+retroagindo (?:os )?seus efeitos a\s+"
    r"(\d{1,2})(?:\.?[º°o])? de ([a-z]+) de (\d{4}))?"
    r"(?:, revogadas as disposicoes em contrario)?\.?"
)


def publication_clause(articles, publication):
    """Only an unqualified, numbered operative clause can establish these dates."""
    if not publication:
        return {}
    try:
        published = date.fromisoformat(publication)
    except (TypeError, ValueError):
        return {}
    found = []
    for article in articles:
        if not isinstance(article, dict) or article.get("status") == "revoked":
            continue
        if re.search(r"\b(?:anexo|regulamento|apendice)\b", folded(article.get("title_path", ""))):
            continue
        match = PUBLICATION.fullmatch(" ".join(folded(article.get("text", "")).split()))
        if not match:
            continue
        fields = {"commencement_date": published.isoformat()}
        if match[1]:
            try:
                effects = date(int(match[3]), MONTHS.index(match[2]) + 1, int(match[1]))
            except ValueError:
                continue
            if effects > published:
                continue
            fields["retroactive_effects_from"] = effects.isoformat()
        found.append(fields)
    return found[0] if len(found) == 1 else {}
