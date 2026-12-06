"""Read signed Minas Gerais laws from SEF's Word HTML, including annex text."""
from datetime import date, datetime
from hashlib import sha256
from html import escape
import re

from overlay.ingest.parsers.commencement import MONTHS, folded, publication_clause
from overlay.ingest.parsers.statutory_articles import ALESP, append_paragraph, start_article
from overlay.ingest.parsers.state_act_capture import plain
from .blocks import read_blocks

CHRONOLOGICAL_URL = "https://www.fazenda.mg.gov.br/empresas/legislacao_tributaria/leis/indice_cronologico.html"

QUOTED_AMENDMENTS_9944 = "6748c6a2746ef9d37b5976ff3ec1ef1c66135afce4dc229a72aa840eb6666838"

HEADING = re.compile(r"(LEI Nº (\d{1,2}\.\d{3}), DE (\d{1,2} DE [A-ZÇ]+ DE \d{4})) \(MG de ?(\d{2}/\d{2}/\d{4})\)", re.I)


def table_rows(table):
    """Keep cells in their printed columns across both kinds of span."""
    rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", table[0], re.I | re.S)
    rendered = []
    rowspans = {}
    for index, row in enumerate(rows):
        rowspans = {column: end for column, end in rowspans.items() if end > index}
        cells = dict.fromkeys(rowspans, "")
        column = 0
        for attrs, value in re.findall(r"<td\b([^>]*)>(.*?)</td>", row, re.I | re.S):
            while column in cells:
                column += 1
            colspan = re.search(r"""\bcolspan=["']?(\d+)""", attrs, re.I)
            rowspan = re.search(r"""\browspan=["']?(\d+)""", attrs, re.I)
            width = int(colspan[1]) if colspan else 1
            height = int(rowspan[1]) if rowspan else 1
            occupied = range(column, column + width)
            if not width or not height or index + height > len(rows) or any(i in cells for i in occupied):
                raise ValueError("invalid span in SEF table")
            cells.update((i, "") for i in occupied)
            cells[column] = plain(value)
            if height > 1:
                rowspans.update((i, index + height) for i in occupied)
            column += width
        if not cells:
            raise ValueError("empty SEF fee-table row")
        rendered.append("<p>" + escape(" | ".join(cells.get(i, "") for i in range(max(cells) + 1))) + "</p>")
    return "".join(rendered)


def final_commencement(text, published):
    """Distinguish the act's commencement from provision-specific fiscal effects."""
    final = folded(text)
    opening = r"art\. \d+[º°]? [-–] esta lei entra em vigor "
    fixed = re.fullmatch(opening + r"em (\d{1,2})[º°]? de ([a-z]+) de (\d{4})\.", final)
    if fixed:
        try:
            effective = date(int(fixed[3]), MONTHS.index(fixed[2]) + 1, int(fixed[1])).isoformat()
        except ValueError:
            return None
        return effective if effective >= published else None

    lead, *effects = final.split("\n")
    phased_opening = re.fullmatch(opening + r"na data de sua publicacao, produzindo efeitos:", lead)
    if phased_opening and effects and all(re.fullmatch(
        r"[ivxlcdm]+ [-–] a partir do primeiro dia do (?:primeiro |segundo |terceiro )?"
        r"mes subsequente ao de sua publicacao, relativamente a(?:o art\. \d+[º°]?|os demais dispositivos)[;.]",
        line,
    ) for line in effects):
        return published
    return None

def extract(content: bytes) -> dict:
    try:
        html = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        html = content.decode("cp1252")
    if re.search(r"<p\b[^>]*>\s*\.{6,}\s*</p>", html, re.I):
        raise ValueError("SEF publication contains a printed omission marker")
    legacy = "WordSection1" not in html
    if not legacy:
        html = re.sub(r"<table\b[^>]*>.*?</table>", table_rows, html, flags=re.I | re.S)
        lines = [b.text for b in read_blocks(html, "class", "WordSection1")]
        heading = HEADING.fullmatch(lines[0])
        if not heading:
            raise ValueError("missing MG law heading or gazette date")
        signatures = []
        for i, line in enumerate(lines[1:], 1):
            signer = re.fullmatch(r"(ROMEU ZEMA NETO|MATEUS SIMÕES DE ALMEIDA)( ANEXO VETADO)?", line)
            if signer:
                signatures.append((i, signer))
        if len(signatures) != 1:
            raise ValueError("missing or ambiguous MG signature")
        signature, signer = signatures[0]
        if not lines[signature - 1].lower().startswith(f"belo horizonte, aos {heading[3].lower()};"):
            raise ValueError("MG signature date disagrees with heading")
        if signer[2]:
            lines[signature:signature + 1] = [signer[1], signer[2].strip()]
        footer = lines[signature + 1:]
        if footer and not footer[0].startswith("ANEXO"):
            # Preserve SEF's cross-references in the rendition, outside the enactment.
            if footer[0] != "Vide:" or len(footer) < 2 or not all(
                re.fullmatch(rf"{index} - Decreto nº \d{{1,2}}\.\d{{3}}, de \d{{1,2}} de [a-zç]+ de \d{{4}}\.", line)
                for index, line in enumerate(footer[1:], 1)
            ):
                raise ValueError("unexpected text after MG signature")
        body = lines[1:signature - 1]
    else:
        tables = re.findall(r"<table\b[^>]*>", html, re.I)
        if len(tables) != 2 or 'id="conteudo_tabela"' not in tables[1]:
            raise ValueError("unverified table structure in legacy MG publication")
        lines = [b.text for b in read_blocks(html, "id", "conteudo")]
        heading = HEADING.fullmatch(" ".join(lines[:2]))
        if (not heading or len(lines) < 7
                or [line.casefold() for line in lines[-2:]] != ["newton cardoso", "governador do estado"]):
            raise ValueError("unsupported legacy MG gazette or signature layout")
        closing = f"Dada no Palácio da Liberdade, em Belo Horizonte, aos {heading[3]}"
        if lines[-3].rstrip(".").casefold() != closing.casefold():
            raise ValueError("MG signature date disagrees with heading")
        body = lines[2:-3]
    title, number, written_date, published = heading.groups()
    day, month, year = folded(written_date).split(" de ")
    enacted = date(int(year), MONTHS.index(month) + 1, int(day)).isoformat()
    published = datetime.strptime(published, "%d/%m/%Y").date().isoformat()
    if published < enacted:
        raise ValueError("MG gazette date precedes the signed enactment")
    articles = []
    reviewed_quotes = legacy and sha256(content).hexdigest() == QUOTED_AMENDMENTS_9944
    title_path = []
    for line in body:
        if line.startswith(("CAPÍTULO ", "SEÇÃO ")):
            title_path = [(0, "heading", line)]
            continue
        if title_path and line.isupper() and not line.startswith("Art."):
            title_path.append((1, "heading", line))
            continue
        marker = re.sub(r"^(Art\. \d+[º°]? -) - ", r"\1 ", line) if legacy else line
        if reviewed_quotes and line.startswith('"Art. 9º - O item "7" da Tabela "F"'):
            # The Assembly's original confirms this is the amending law's own article.
            marker = line[1:]
        article = ALESP.match_article_start(marker)
        legacy_label = re.match(r"^Art\.\s*(\d+)", line) if legacy else None
        if legacy_label and article != str(len(articles) + 1):
            # The captured art. 1 quotation prints these nested labels without repeated quotes.
            if not (reviewed_quotes and len(articles) == 1 and legacy_label[1] in {"7", "8", "12"}):
                raise ValueError("unresolved article boundary in legacy MG publication")
        # SEF prints amended provisions inside the enacting article, sometimes
        # with unmatched quotes. Only the next numbered enactment opens a unit.
        if article == str(len(articles) + 1):
            articles.append(start_article(article, line, title_path))
        elif articles:
            append_paragraph(articles[-1], line)
    if not articles:
        raise ValueError("no numbered MG enactment")
    dates = publication_clause(articles, published)
    # In these enactments, effects in a subsequent fiscal year qualify the
    # effects, while the act expressly commences on publication.
    if re.fullmatch(
        r"art\. \d+[º°]? [-–] esta lei entra em vigor na data de sua publicacao, "
        r"produzindo efeitos (?:a partir do exercicio de \d{4}|"
        r"a partir do primeiro dia do exercicio financeiro subsequente, apos decorridos noventa dias da publicacao|"
        r"a partir de cento e oitenta dias contados da data de sua publicacao|"
        r"no exercicio financeiro subsequente ao de sua publicacao)\.",
        folded(articles[-1]["text"]),
    ):
        dates["commencement_date"] = published
    if "commencement_date" not in dates and (effective := final_commencement(articles[-1]["text"], published)):
        dates["commencement_date"] = effective
    return {
        **dates,
        "number": number.replace(".", ""), "date": enacted, "publication_date": published,
        "title": title, "text": "\n".join(lines), "articles": articles,
    }
