"""Read the signed SEFAZ-PB law, including amendments to the two earlier laws."""
from .article_blocks import article_blocks
from .body import body_lines

TITLE = "LEI Nº 14.679, DE 16 DE SETEMBRO DE 2026."
PUBLICATION = "PUBLICADA NO DOE DE 17.09.2026"
SIGNATURE = "Paço da Assembleia Legislativa do Estado da Paraíba,"


def extract(content: bytes) -> dict:
    lines = body_lines(content, encoding="utf-8")
    # The breadcrumb and page banner repeat the title. The signed body pairs it
    # with the DOE publication date, distinct from the earlier provisional act.
    starts = [i for i in range(len(lines) - 1) if lines[i:i + 2] == [TITLE, PUBLICATION]]
    if len(starts) != 1:
        raise ValueError("Missing or ambiguous official Paraíba law heading")
    start, = starts
    end = lines.index("ADRIANO GALDINO", start)
    if lines[end + 1:end + 2] != ["PRESIDENTE"]:
        raise ValueError("Incomplete Paraíba presidential signature")
    last, delimiter, _ = lines[end - 1].partition(SIGNATURE)
    if not delimiter or last.strip() != "Art. 5º Esta Lei entra em vigor na data de sua publicação.":
        raise ValueError("Missing final Paraíba article or signature date line")
    return {
        "number": "14679",
        "date": "2026-09-16",
        "title": TITLE,
        "text": "\n".join(lines[start:end + 2]),
        "articles": article_blocks([*lines[start:end - 1], last.strip()], list("12345")),
    }
