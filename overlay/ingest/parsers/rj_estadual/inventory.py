"""Read act IDs, publication metadata and the next page from ALERJ's ordinary-law index."""
from html.parser import HTMLParser
import re
from urllib.parse import parse_qs, urlsplit


ORIGIN = "https://alerjln1.alerj.rj.gov.br"
DOC = re.compile(r"/contlei\.nsf/[a-f0-9]{32}/([a-f0-9]{32})\?OpenDocument", re.I)


class Listing(HTMLParser):
    def __init__(self):
        super().__init__()
        self.records = {}
        self.navigation = {}
        self.cells = []
        self.act = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        target = dict(attrs).get("data-role", "")
        if tag == "tr":
            self.cells = []
            self.act = None
        elif tag == "td":
            self.cell = []
        elif tag == "a" and (match := DOC.fullmatch(target)):
            self.act = match.group(1).lower()
            self.act_url = ORIGIN + target
        elif tag == "area" and urlsplit(target).path.lower() == "/contlei.nsf/leiordint":
            params = parse_qs(urlsplit(target).query)
            if params.get("Start"):
                self.navigation[int(params["Start"][0])] = target

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag == "td" and self.cell is not None:
            self.cells.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.act:
            if len(self.cells) != 6 or self.act in self.records:
                raise ValueError(f"invalid or duplicate publisher row for {self.act}")
            number, year, _, status, summary, source = self.cells
            self.records[self.act] = {
                "url": self.act_url, "number": number, "publisher_year": year,
                "year": int(year) if re.fullmatch(r"[1-9]\d{3}", year) else None,
                "publisher_status": status, "summary": summary, "authorship": source,
            }
            self.act = None


def parse_page(data, start):
    text = data.decode("utf-8")
    if not text.rstrip().lower().endswith("</html>"):
        raise ValueError("incomplete ALERJ listing")
    parser = Listing()
    parser.feed(text)
    parser.close()
    if not parser.records or not parser.navigation:
        raise ValueError("unrecognized or empty ALERJ act listing")
    later = sorted(value for value in parser.navigation if value > start)
    if len(later) > 1:
        raise ValueError("ambiguous forward pagination")
    return parser.records, parser.navigation[later[0]] if later else None
