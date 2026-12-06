"""Read the printed body of an HTML act, keeping inline text and table cells in order."""

from html.parser import HTMLParser


class PrintedBody(HTMLParser):
    def __init__(self, *, tabular: bool):
        super().__init__()
        self.tabular = tabular
        self.in_body = False
        self.complete = False
        self.row = None
        self.deleted = 0
        self.parts = []
        self.lines = []

    def flush(self):
        line = " ".join("".join(self.parts).split())
        if line:
            self.lines.append(line)
        self.parts.clear()

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.in_body = True
        if not self.in_body:
            return
        if tag in {"del", "s", "strike"}:
            self.deleted += 1
        if self.tabular and tag == "tr":
            self.flush()
            self.row = []
        elif self.row is None and tag in {"br", "p", "div", "td", "tr"}:
            self.flush()

    def handle_data(self, data):
        if self.in_body and (not self.deleted or data.isspace()):
            self.parts.append(data)

    def handle_endtag(self, tag):
        if not self.in_body:
            return
        if tag in {"del", "s", "strike"}:
            self.deleted -= 1
        if self.row is not None:
            if tag in {"td", "th"}:
                self.row.append(" ".join("".join(self.parts).split()))
                self.parts.clear()
            elif tag == "tr":
                self.lines.append(" | ".join(self.row))
                self.row = None
                self.parts.clear()
        elif tag in {"p", "div", "td", "tr", "body"}:
            self.flush()
        if tag == "body":
            self.in_body = False
            self.complete = True


def body_lines(content: bytes, *, encoding: str, tabular: bool = False) -> list[str]:
    parser = PrintedBody(tabular=tabular)
    parser.feed(content.decode(encoding))
    parser.close()
    if not parser.complete or parser.row is not None or parser.deleted:
        raise ValueError("Incomplete official HTML body")
    return parser.lines
