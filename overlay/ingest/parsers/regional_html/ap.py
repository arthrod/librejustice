"""Read the consolidated law published by the Amapá legislative assembly."""

import re
from html.parser import HTMLParser

from .article_blocks import article_blocks

TITLE = "LEI Nº 0066, DE 03 DE MAIO DE 1993"
SIGNATURE = "Macapá, 03 de maio de 1993."


# Match the publisher's legislative annotations without losing operative
# parentheticals (amounts, time limits, descriptions of medical conditions).
_NOTE = re.compile(
    r"\(\s*(?:redação\b|incluíd[ao]\b|revogad[ao]\b|promulgad[ao]\b|alterad[ao]\b|"
    r"parágrafo quarto transformado\b)[^()]*\)|\brevogado pela Lei[^()\n]+\)",
    re.IGNORECASE,
)


class _LegislativeText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.block = None
        self.paragraphs = []
        self.struck = 0
        self.original = []
        self.visible = []

    def handle_starttag(self, tag, attrs):
        if tag in {"h1", "h2", "p"}:
            self.block = tag
            self.original = []
            self.visible = []
            self.struck = 0
        elif tag in {"s", "strike", "del"}:
            self.struck += 1
        elif tag == "br":
            self.handle_data(" ")

    def handle_data(self, data):
        if self.block:
            self.original.append(data)
            if not self.struck:
                self.visible.append(data)

    def handle_endtag(self, tag):
        if tag in {"s", "strike", "del"} and self.struck:
            self.struck -= 1
        if tag != self.block:
            return
        visible = " ".join("".join(self.visible).replace("\xad", "").split())
        original = "".join(self.original).strip()
        # The assembly strikes even the article number on wholly repealed
        # provisions. Keep its identifier with the remaining official citation.
        if (
            re.search(r"revogad[oa] pela Lei", visible, re.IGNORECASE)
            and self.original != self.visible
        ):
            marker = re.match(
                r"^(Art\.?\s*\d+(?:-[A-Z]+)?[.º]?|§\s*\d+[º°]?|[IVXLCDM]+\s*[-–])",
                original,
                re.IGNORECASE,
            )
            if marker and (note := _NOTE.search(visible)):
                visible = marker[1] + " " + note[0]
        if visible:
            self.paragraphs.append((self.block, visible))
        self.block = None


def extract(content: bytes) -> dict:
    parser = _LegislativeText()
    parser.feed(content.decode("utf-8"))
    parser.close()
    paragraphs = parser.paragraphs
    start = paragraphs.index(("h1", TITLE))
    end = paragraphs.index(("p", SIGNATURE), start)
    signature = paragraphs[end : end + 3]
    if signature != [("p", SIGNATURE), ("p", "ANNÍBAL BARCELLOS"), ("p", "Governador")]:
        raise ValueError("incomplete Amapá signature")
    blocks = [text for _, text in paragraphs[start:end]]
    if blocks[-1] != "Art. 278. Revogam-se as disposições em contrário.":
        raise ValueError("incomplete final Amapá article")
    expected = []
    for number in range(1, 279):
        expected.append(str(number))
        if number in {70, 116, 232}:
            expected.append(f"{number}-A")
    articles = article_blocks(blocks, expected)
    for article in articles:
        text = article["text"]
        notes = _NOTE.findall(text)
        if notes:
            article["editorial_notes"] = notes
            article["text"] = "\n".join(
                line.rstrip()
                for line in _NOTE.sub("", text).splitlines()
                if line.strip()
            )
    return {
        "number": "66",
        "date": "1993-05-03",
        "publication_date": "1993-05-13",
        "title": TITLE,
        "consolidated": True,
        "text": "\n".join(blocks + [text for _, text in signature]),
        "articles": articles,
    }
