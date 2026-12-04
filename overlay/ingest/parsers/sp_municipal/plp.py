"""Read editions published by the Procuradoria da Câmara in the Portal da Legislação Paulistana."""
from datetime import date
import hashlib
from html import escape
from html.parser import HTMLParser
import re
from urllib.parse import urlencode

from overlay.ingest.parsers.sp_municipal import parser

ENDPOINT = "https://plpconsulta.saopaulo.sp.leg.br/Forms/MostrarArquivo"
KINDS = {"lei": "LEI", "decreto": "DEC"}


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "br", "tr", "li", "div"):
            self.text.append("\n")
        elif tag == "td":
            self.text.append(" ")

    def handle_data(self, data):
        self.text.append(data)

    def value(self):
        return "\n".join(line for chunk in "".join(self.text).splitlines() if (line := " ".join(chunk.split())))


def region(html, name):
    found = re.search(r"<!--\s*#BeginEditable\s+['\"]" + name + r"['\"]\s*-->(.*?)"
                      r"<!--\s*#EndEditable(?:\s+['\"][^'\"]*['\"])?\s*-->", html, re.I | re.S)
    if not found:
        raise ValueError(f"PLP edition is missing its complete {name} section")
    return found[1]


def subject_key(value):
    from overlay.ingest.parsers.sp_municipal.archive import normalized_summary
    # Preserve referenced law numbers and strip only the publisher's trailing project tag.
    value = re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", value)
    value = re.sub(r"(?i)\bl\.\s*(?=\d)", "lei ", value)
    key = normalized_summary(value)
    key = re.sub(r"\s+pl\s+\d+\s+\d+$", "", key)
    key = re.sub(r"\b(lei(?: municipal)?|decreto) no (?=\d)", r"\1 ", key)
    return re.sub(r"\blei municipal (?=\d)", "lei ", key)


def dated_identity(row, printed, html, body, captures):
    from overlay.ingest.parsers.sp_municipal.full_text import prefeitura_urls
    if abs((date.fromisoformat(row["date"]) - date.fromisoformat(printed[2])).days) > 7:
        raise ValueError("PLP published date falls outside the indexed week")
    signature = re.search(r"(?im)^prefeitura do munic[íi]pio de s[ãa]o paulo,?\s+(?:aos?|em)\s+"
                          r"(\d{1,2})\s+de\s+([^\W\d_]+)\s+de\s+(\d{4})", body)
    if not signature:
        signature = re.search(r"(?im)^c[âa]mara municipal de s[ãa]o paulo,?\s+(\d{1,2})\s+de\s+([^\W\d_]+)"
                              r"\s+de\s+(\d{4})[.\s]+(?=O Presidente\b)", body)
    if not signature or parser._parse_pt_date(*signature.groups()) != printed[2]:
        raise ValueError("PLP printed signature does not confirm the discrepant date")
    section = region(html, "revoga/vigencia/vide/ementa")
    match = re.search(r"<div\s+class=['\"]ementa['\"][^>]*>(.*?)</div>", section, re.S | re.I)
    if not match:
        raise ValueError("PLP lacks a comparable subject")
    plp_subject = VisibleText()
    plp_subject.feed(match[1])
    key = subject_key(plp_subject.value())
    if len(set(key.split())) < 5:
        raise ValueError("PLP subject lacks distinctive details")
    _, city_url = prefeitura_urls(row)
    data = captures.read(city_url)
    for markup in re.findall(r'<div[^>]*class="[^"]*\bbx-ementa\b[^"]*"[^>]*>(.*?)</div>',
                             data.decode("utf-8"), re.I | re.S):
        city_subject = VisibleText()
        city_subject.feed(markup)
        city_key = subject_key(city_subject.value())
        same = city_key == key
        project = None
        if not same and [w for w in city_key.split() if w != "e"] == [w for w in key.split() if w != "e"]:
            city_bill = re.search(r"(?i)\bPL\s*([0-9]+)\s*/\s*([0-9]{2,4})\W*$", city_subject.value())
            if city_bill:
                bill = VisibleText()
                bill.feed(region(html, "epigrafeMenor"))
                published = re.search(r"(?i)Projeto de Lei\s+n[º°o.]?\s*(\d+)\s*/\s*(\d{2,4})", bill.value())
                if published and published.groups() == city_bill.groups():
                    project = "/".join(published.groups())
        if same or project:
            return {**({"matching_project": project} if project else {}),"source_url": city_url, "sha256": hashlib.sha256(data).hexdigest(),
                    "prefeitura_date": row["date"], "plp_date": printed[2], "printed_signature": signature.group(),
                    "prefeitura_ementa": city_subject.value(), "plp_ementa": plp_subject.value()}
    raise ValueError("PLP and Prefeitura subjects do not establish the same law")


def amendment_articles(text):
    """Keep verbatim replacement articles within the article that introduces them."""
    from overlay.ingest.parsers.sp_municipal.full_text import ARTICLE, article_number
    starts = list(re.finditer(r'(?im)^["“]\s*Art(?:igo|\.)?\s+\d', text))
    if not starts:
        return None
    marks = list(ARTICLE.finditer(text))
    quoted = []
    for start in starts:
        before = text[:start.start()].rstrip()
        if not re.search(r"(?i)seguinte reda[çc][ãa]o\s*:\s*$", before):
            continue
        parents = [mark for mark in marks if mark.start() < start.start()
                   and not any(a <= mark.start() < b for a, b in quoted)]
        if not parents or not article_number(parents[-1]).isdigit():
            raise ValueError("PLP quoted amendment lacks its introducing statutory article")
        following = str(int(article_number(parents[-1])) + 1)
        end = next((mark.start() for mark in marks if mark.start() > start.start() and article_number(mark) == following
                    and re.search(r'["”][.)]?\s*$', text[start.start():mark.start()])), None)
        if end is None:
            raise ValueError("PLP quoted amendment lacks a confirmed closing boundary")
        quoted.append((start.start(), end))
    if not quoted:
        return None
    outer = [mark for mark in marks if not any(a <= mark.start() < b for a, b in quoted)]
    return [{"number": article_number(mark), "text": text[mark.start():outer[i+1].start() if i+1 < len(outer) else None].strip(),
             "history": "unavailable"} for i, mark in enumerate(outer)]


def resolve(row, manifest, captures, number):
    kind = KINDS[row["doc_type"]]
    url = ENDPOINT + "?" + urlencode({"ANO": row["date"][:4], "DOCUMENTO": "Atualizado", "NUMERO": number, "TIPO": kind})
    data = captures.read(url)
    if len(data) < 100 or not data.lstrip().lower().startswith((b"<!doctype", b"<html")):
        raise ValueError("PLP returned no statutory HTML")
    html = data.decode("utf-8-sig")
    parser._validate_html_completeness(html, allow_partial=False)
    # The publisher's own Texto Compilado control hides precisely the strike elements.
    active = re.sub(r"<strike\b[^>]*>.*?</strike\s*>", "", html, flags=re.S | re.I)
    if re.search(r"</?strike\b", active, re.I):
        raise ValueError("PLP has an incomplete amendment span")
    header = VisibleText()
    header.feed(region(active, "epigrafe"))
    printed = parser._metadata_from_heading(header.value())
    if not printed or printed[:2] != (row["doc_type"], number):
        raise ValueError("PLP published title conflicts with the inventory identity")
    status_html = region(active, "revoga/vigencia/vide/ementa") if "revoga/vigencia/vide/ementa" in active else ""
    repeal_field = re.search(r"<div\s+class=['\"]vigencia['\"][^>]*>(.*?)</div>", status_html, re.S | re.I)
    repeal = VisibleText()
    if repeal_field:
        repeal.feed(repeal_field[1])
    notice = next((line for line in repeal.value().splitlines() if re.match(r"^Revogad[ao] (por|pel[ao]) ", line, re.I)), "")
    if notice:
        # In a wholly repealed act the publisher strikes the entire original.
        # Its print control exposes that edition by switching the tachado span style.
        active = re.sub(r"(<div\s+class=['\"]preambulo['\"][^>]*>\s*<span)\s+class=['\"]tachado['\"]",
                        r"\1", active, count=1, flags=re.I)
    active_body = region(active, "artigos")
    content = VisibleText()
    content.feed(active_body)
    reader_text = content.value()
    identity = None
    if printed[2] != row["date"]:
        identity = dated_identity(row, printed, active, reader_text, captures)
    if not re.search(r"(?im)^Art(?:igo|\.)?\s*(?:[1-9]|[ÚU]nico)", reader_text):
        raise ValueError("PLP has no identified operative article")
    parser_body = active_body
    if notice:
        # The publisher leaves unbalanced paragraph tags around some entirely repealed acts.
        # Parse the print-visible lines from that same, bounded body.
        parser_body = "".join(f"<p>{escape(line)}</p>" for line in reader_text.splitlines())
    parser_input = (f"<html><head><title>{escape(header.value())}</title></head>"
                    f"<body><div class='customStyle'>{parser_body}</div></body></html>")
    doc = parser._parse_html_document(parser_input.encode(), manifest, source_url=url,
                                      capture_sha256=hashlib.sha256(data).hexdigest(), capture_role="consolidated_text")
    if not doc or (doc["doc_type"], doc["number"], doc["date"]) != printed or not doc.get("articles"):
        raise ValueError("PLP rendered title or provisions do not identify the indexed act")
    if identity:
        doc.update(id=row["id"], date=row["date"], publisher_identity=identity)
    elif doc["id"] != row["id"]:
        raise ValueError("PLP rendered title or provisions do not identify the indexed act")
    if outer := amendment_articles(reader_text):
        doc["articles"] = outer
    if notice:
        doc["status"] = "revoked"
        doc["status_evidence"] = {"source_url": url, "sha256": doc["capture"]["sha256"],
                                  "field": "Vigência", "value": notice}
    return {**doc, "text": reader_text, "consolidated": True, "prefeitura_inventory_url": row["source_url"],
            "edition": "PLP historical repealed text" if notice else "PLP Texto Compilado"}
