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
    in_articles = False
    for paragraph in paragraphs:
        text = plain(paragraph)
        if re.match(r"^(Palácio do Governo|Curitiba,|Palácio Iguaçu)", text, re.I):
            in_articles = False
            continue
        label = re.search(r'<b\b[^>]*class="labelAto"[^>]*>(.*?)</b>', paragraph, re.I | re.S)
        if label:
            number = ALESP.match_article_start(plain(label[1]))
            if number:
                in_articles = True
                articles.append(start_article(number, text, []))
                continue
            elif plain(label[1]).lower().startswith("art"):
                raise ValueError("unrecognized Paraná article label")
        if in_articles and text:
            articles[-1]["text"] += "\n" + text
    return title, inputs.values["nroAto"], date, articles, "unknown", "\n\n".join(plain(p) for p in paragraphs if plain(p))


def parse(raw_input, manifest):
    return parse_capture(raw_input, manifest, "www.legislacao.pr.gov.br", "parana", extract)


def parse_inventory(raw_input, manifest):
    from pathlib import Path
    from overlay.ingest.core.runner import InventoryResult, REPO_ROOT
    from overlay.ingest.parsers.pr_estadual.catalog import parse_catalog
    if isinstance(raw_input, (str, Path)) and Path(raw_input).is_dir():
        from overlay.ingest.parsers.pr_estadual.assembly import combine, parse_assembly
        query = manifest["index_count_query"]
        casa = parse_catalog(REPO_ROOT / query["casa_civil_archive"], manifest, parse)
        return combine(casa, parse_assembly(Path(raw_input) / "alep", manifest))
    if isinstance(raw_input, (str, Path)) and str(raw_input).endswith(".tar.gz"):
        return parse_catalog(raw_input, manifest, parse)
    return InventoryResult(1, parse(raw_input, manifest), index_count=1)
