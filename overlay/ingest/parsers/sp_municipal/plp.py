"""Read editions published by the Procuradoria da Câmara in the Portal da Legislação Paulistana."""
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


def resolve(row, manifest, captures, number):
    kind = KINDS[row["doc_type"]]
    url = ENDPOINT + "?" + urlencode({"ANO": row["date"][:4], "DOCUMENTO": "Atualizado", "NUMERO": number, "TIPO": kind})
    data = captures.read(url)
    if len(data) < 100 or not data.lstrip().lower().startswith((b"<!doctype", b"<html")):
        raise ValueError("PLP returned no statutory HTML")
    html = data.decode("utf-8-sig")
    # The publisher's own Texto Compilado control hides precisely the strike elements.
    active = re.sub(r"<strike\b[^>]*>.*?</strike\s*>", "", html, flags=re.S | re.I)
    if re.search(r"</?strike\b", active, re.I):
        raise ValueError("PLP has an incomplete amendment span")
    header = VisibleText()
    header.feed(region(active, "epigrafe"))
    printed = parser._metadata_from_heading(header.value())
    if printed != (row["doc_type"], number, row["date"]):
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
    if not re.search(r"(?im)^Art(?:igo|\.)?\s*(?:[1-9]|[ÚU]nico)", reader_text):
        raise ValueError("PLP has no identified operative article")
    parser_input = active
    if notice:
        # The publisher leaves unbalanced paragraph tags around some entirely repealed acts.
        # Parse the print-visible lines from that same, bounded body.
        paragraphs = "".join(f"<p>{escape(line)}</p>" for line in reader_text.splitlines())
        parser_input = f"<html><head><title>{escape(header.value())}</title></head><body>{paragraphs}</body></html>"
    doc = parser._parse_html_document(parser_input.encode(), manifest, source_url=url,
                                      capture_sha256=hashlib.sha256(data).hexdigest(), capture_role="consolidated_text")
    if not doc or doc["id"] != row["id"] or not doc.get("articles"):
        raise ValueError("PLP rendered title or provisions do not identify the indexed act")
    if notice:
        doc["status"] = "revoked"
        doc["status_evidence"] = {"source_url": url, "sha256": doc["capture"]["sha256"],
                                  "field": "Vigência", "value": notice}
    return {**doc, "text": reader_text, "consolidated": True, "prefeitura_inventory_url": row["source_url"],
            "edition": "PLP historical repealed text" if notice else "PLP Texto Compilado"}
