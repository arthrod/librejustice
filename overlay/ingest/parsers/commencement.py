"""Read an act's express commencement and any distinct retrospective date."""
from datetime import date
import re
import unicodedata


def folded(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold())
                   if not unicodedata.combining(c))


MONTHS = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()
PUBLICATION = re.compile(
    r"(?:artigo|art\.?)\s*\d+(?:\.?[º°o])?\s*[.\-–—]?\s*"
    r"(?:esta|este|[ao] presente)\s+(?:lei(?: complementar)?|decreto(?:-lei)?|resolucao)\s+"
    r"entra(?:ra)? em vigor (?:na data (?:de sua|da) publicacao"
    r"|(?:em|a partir de) (?P<day>\d{1,2})(?:\.?[º°o])? de (?P<month>[a-z]+) de (?P<year>\d{4}))"
    r"(?:,?\s+(?:retroagindo (?:os )?seus efeitos a|produzindo efeitos financeiros a contar de)\s+"
    r"(?P<effect_day>\d{1,2})(?:\.?[º°o])? de (?P<effect_month>[a-z]+) de (?P<effect_year>\d{4}))?"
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
        try:
            commencement = published
            if match["day"]:
                commencement = date(int(match["year"]), MONTHS.index(match["month"]) + 1, int(match["day"]))
            if commencement < published:
                continue
            fields = {"commencement_date": commencement.isoformat()}
            if match["effect_day"]:
                if match["day"]:
                    continue
                effects = date(int(match["effect_year"]), MONTHS.index(match["effect_month"]) + 1,
                               int(match["effect_day"]))
                if effects > published:
                    continue
                fields["retroactive_effects_from"] = effects.isoformat()
        except ValueError:
            continue
        found.append(fields)
    return found[0] if len(found) == 1 else {}
