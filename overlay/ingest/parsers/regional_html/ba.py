"""Read the HTML document embedded as escaped text on Bahia's SEDUR page."""

from html.parser import HTMLParser

from .article_blocks import article_blocks

TITLE = "LEI Nº 14.800, DE 17 DE DEZEMBRO DE 2024"
SIGNATURE = "PALÁCIO DO GOVERNO DO ESTADO DA BAHIA, em 17 de dezembro de 2024."


class _EmbeddedSource(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.fragments = []

    def handle_starttag(self, tag, attrs):
        if tag == "div":
            classes = dict(attrs).get("class", "").split()
            if self.depth or "field--name-body" in classes:
                self.depth += 1
        if self.depth and tag in {"br", "p"}:
            self.fragments.append("\n")

    def handle_endtag(self, tag):
        if self.depth and tag == "div":
            self.depth -= 1

    def handle_data(self, data):
        if self.depth:
            self.fragments.append(data)


class _LawBody(HTMLParser):
    def __init__(self):
        super().__init__()
        self.body = False
        self.complete = False
        self.fragments = []

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.body = True
        elif self.body and tag in {"p", "br", "pre", "h1"}:
            self.fragments.append("\n")

    def handle_endtag(self, tag):
        if tag == "body" and self.body:
            self.body = False
            self.complete = True

    def handle_data(self, data):
        if self.body:
            self.fragments.append(data)


def extract(content: bytes) -> dict:
    source = _EmbeddedSource()
    source.feed(content.decode("utf-8"))
    source.close()
    body = _LawBody()
    body.feed("".join(source.fragments))
    body.close()
    lines = [
        line.strip() for line in "".join(body.fragments).splitlines() if line.strip()
    ]
    if (
        not body.complete
        or lines[:1] != [TITLE]
        or lines[-1:] != ["Secretária de Desenvolvimento Urbano"]
    ):
        raise ValueError("incomplete or unidentified Bahia law")
    end = lines.index(SIGNATURE)
    if lines[end - 1] != "Esta Lei entra em vigor na data de sua publicação.":
        raise ValueError("incomplete final Bahia article")
    return {
        "number": "14800",
        "date": "2024-12-17",
        "title": TITLE,
        "text": "\n".join(lines),
        "consolidated": False,
        "articles": article_blocks(lines[:end], [str(n) for n in range(1, 12)]),
    }
