"""Read ordinary-law paragraphs in the Sistema Estadual de Legislação act form."""
import re
from datetime import datetime
from html.parser import HTMLParser

from overlay.ingest.parsers.state_act_capture import parse_capture, plain
from overlay.ingest.parsers.statutory_articles import ALESP, start_article


class Inputs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}

    def handle_starttag(self, tag, attrs):
        if tag == "input":
            data = dict(attrs)
            self.values[data.get("name")] = data.get("value")


def extract(body):
    html = body.decode("utf-8")
    form = re.search(r'<form\b[^>]*\bid="exibirAtoForm"[^>]*>(.*?)</form>', html, re.I | re.S)
    if not form:
        raise ValueError("missing Paraná act form")
    content = form[1]
    inputs = Inputs()
    inputs.feed(content)
    if inputs.values.get("codTipoAto") != "1":
        raise ValueError("unsupported Paraná act type")
    date = datetime.strptime(inputs.values["dataAto"], "%d/%m/%Y").date().isoformat()
    title = plain(re.search(r"<h3>(.*?)</h3>", content, re.I | re.S)[1])
    articles = []
    paragraphs = re.findall(r"<p\b[^>]*>(.*?)</p>", content, re.I | re.S)
    for paragraph in paragraphs:
        label = re.search(r'<b\b[^>]*class="labelAto"[^>]*>(.*?)</b>', paragraph, re.I | re.S)
        if label:
            number = ALESP.match_article_start(plain(label[1]))
            if number:
                articles.append(start_article(number, plain(paragraph), []))
            elif plain(label[1]).lower().startswith("art"):
                raise ValueError("unrecognized Paraná article label")
            elif articles and plain(label[1]):
                raise ValueError("additional labeled Paraná provision requires review")
    return title, inputs.values["nroAto"], date, articles, "unknown", "\n\n".join(plain(p) for p in paragraphs if plain(p))


def parse(raw_input, manifest):
    return parse_capture(raw_input, manifest, "www.legislacao.pr.gov.br", "parana", extract)
