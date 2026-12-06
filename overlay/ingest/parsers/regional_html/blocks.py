"""Read the publisher's law container, including HTML with implied paragraph ends."""

from dataclasses import dataclass
from html.parser import HTMLParser


@dataclass(frozen=True)
class Block:
    attrs: dict
    text: str


class LawBlocks(HTMLParser):
    def __init__(self, attribute, value):
        super().__init__()
        self.attribute = attribute
        self.value = value
        self.blocks = []
        self.depth = 0
        self.closed = False
        self.attrs = None
        self.parts = []
        self.deleted = 0

    def flush(self):
        text = " ".join("".join(self.parts).split())
        if self.attrs is not None and text:
            self.blocks.append(Block(self.attrs, text))
        self.parts = []
        self.attrs = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div" and attrs.get(self.attribute) == self.value:
            if self.depth or self.closed:
                raise ValueError("duplicate law container")
            self.depth = 1
        elif self.depth:
            if tag == "div":
                self.depth += 1
            if tag in {"p", "h1"}:
                if self.deleted:
                    raise ValueError("unclosed deletion at paragraph boundary")
                self.flush()
                self.attrs = attrs
            elif tag == "br":
                self.parts.append(" ")
            elif tag in {"s", "strike", "del"}:
                self.deleted += 1

    def handle_data(self, data):
        if self.attrs is not None and not self.deleted:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag in {"p", "h1"}:
            self.flush()
        elif tag in {"s", "strike", "del"}:
            self.deleted -= 1
        elif tag == "div":
            self.depth -= 1
            if not self.depth:
                self.flush()
                self.closed = True


def read_blocks(html, attribute, value):
    parser = LawBlocks(attribute, value)
    parser.feed(html)
    parser.close()
    if not parser.closed or not parser.blocks or parser.deleted:
        raise ValueError("incomplete law container")
    return parser.blocks
