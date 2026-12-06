"""Offline interpretation of Câmara LegIn publication records and their linked editions."""
from hashlib import sha256
from html.parser import HTMLParser
import re
from urllib.parse import urljoin, urlsplit

from . import official_sources as sources
from .annexes import References
from .verify_publication_sample import verify_visible_body

_SUFFIX = re.compile(
    r"(?P<prefix>https://www2\.camara\.leg\.br/legin/fed/[\w/-]+?-\d+)-"
    r"(?P<suffix>norma-pl|publicacaooriginal-\d+-pl|normaatualizada-pl)\.html"
)
_ROLES = {"original": r"publicacaooriginal-\d+-pl", "compiled": "normaatualizada-pl"}
_ANNEX = re.compile(r"anex[oa]|tabela|mapa|quadro|figura", re.I)


class _Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.anchors = []
        self.href = None
        self.label = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.label = []

    def handle_data(self, data):
        if self.href:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.anchors.append((self.href, " ".join(" ".join(self.label).split())))
            self.href = None


def discover(raw, url):
    """Return only attested links, scoped to the specific LegIn record key."""
    parent = _SUFFIX.fullmatch(url)
    if parent is None:
        raise ValueError("unexpected Câmara record URL")
    prefix = parent["prefix"] + "-"
    html = sources._decode_publication(raw)
    anchors = _Anchors()
    anchors.feed(html)
    anchors.close()
    found = {}
    for href, label in anchors.anchors:
        link = urljoin(url, href)
        if not link.startswith(prefix) or urlsplit(link).query or urlsplit(link).fragment:
            continue
        tail = link[len(prefix):]
        role = None
        if re.fullmatch(r"publicacaooriginal-\d+-pl\.html", tail) and re.search(r"publicação original", label, re.I):
            role = "original"
        elif tail == "normaatualizada-pl.html" and re.search(r"texto atualizado", label, re.I):
            role = "compiled"
        elif _ANNEX.search(tail) or _ANNEX.search(label):
            role = "republication_annex" if "republicacao" in tail else "annex"
        if role and link != url:
            found[link] = role
    if parent["suffix"] != "norma-pl":
        refs = References()
        refs.feed(body_html(raw))
        refs.close()
        for _, href in refs.assets:
            if href and not href.startswith(("#", "data:")):
                link = urljoin(url, href)
                if link.startswith(prefix) and not _SUFFIX.fullmatch(link):
                    found.setdefault(link, "republication_annex" if "republicacao" in link[len(prefix):] else "annex")
    return [{"role": role, "url": link} for link, role in sorted(found.items())]


def body_html(raw):
    """Isolate the legal heading, ementa and complete text div of a portal edition."""
    page = sources._decode_publication(raw)
    main = re.search(r'<div\s+class=["\']textoNorma["\']\s*>', page, re.I)
    if main is None:
        if not sources._is_complete_html(page):
            raise ValueError("incomplete Câmara HTML")
        # Updated HTML is often a standalone word-processor export.
        if re.search(r'\b(?:rodapeTexto|textoNorma|portal-header)\b', page, re.I):
            raise ValueError("missing Câmara statutory body")
        return page
    headings = list(re.finditer(r"<h1\b[^>]*>.*?</h1\s*>", page[:main.start()], re.I | re.S))
    footer = re.search(r'<div\s+class=["\']rodapeTexto["\']\s*>', page[main.end():], re.I)
    if not headings or footer is None:
        raise ValueError("incomplete Câmara statutory wrapper")
    body = page[headings[-1].start():main.end() + footer.start()]
    divs = re.findall(r"</?div\b[^>]*>", body, re.I)
    if sum(-1 if tag.startswith("</") else 1 for tag in divs) != 0:
        raise ValueError("unclosed Câmara statutory wrapper")
    if not re.search(r'<div\s+class=["\']texto["\']\s*>', body, re.I):
        raise ValueError("missing Câmara statutory body")
    # LegIn uses two BRs as a paragraph break even inside a single P element.
    return re.sub(r"(?:<br\s*/?>\s*){2,}", "</p><p>", body, flags=re.I)


def _schedule_gaps(text):
    # A budget may summarize department totals inside an article while the
    # referenced schedules (normally printed after signature) remain absent.
    signature = re.search(r"(?im)^\s*(?:Rio de Janeiro|Brasília|Capital Federal),\s*(?:em\s+)?\d", text)
    if not signature:
        return []
    articles, endmatter = text[:signature.start()], text[signature.end():]
    gaps = []
    for match in re.finditer(
        r"(?:serão os das|(?:máximo|maximo) previsto na)\s+"
        r"(tabellas?\s+[A-Z](?:,\s*[A-Z])*(?: e [A-Z])?)(?=\.)"
        r"|(?:especificações do|na forma dos)\s+"
        r"(Anexos?\s+n[º°]s?\s+\d+(?: a \d+)?)(?=,)",
        articles, re.I,
    ):
        label = match[1] or match[2]
        if match[1]:
            tokens = re.findall(r"\b[A-Z]\b", match[1])
            heading = r"tabell?as?"
        else:
            ends = [int(n) for n in re.findall(r"\d+", label)]
            tokens = range(ends[0], ends[-1] + 1)
            heading = r"anexos?(?:\s+n[º°]s?)?"
        if any(not re.search(rf"(?im)^\s*{heading}\s+{token}\b", endmatter) for token in tokens):
            gaps.append({"reason": "referenced_schedule_absent_after_signature", "label": label})
    return gaps


def parse_version(raw, url, role, row, *, fetched_at, annex_urls=()):
    """Bind one captured edition to its frozen identity before scoring its text."""
    edition = _SUFFIX.fullmatch(url)
    if role not in _ROLES or not edition or not re.fullmatch(_ROLES[role], edition["suffix"]):
        raise ValueError("Câmara edition role differs from publication URL")
    if detail := row.get("detail_url"):
        catalogue = _SUFFIX.fullmatch(detail)
        if not catalogue or catalogue["prefix"] != edition["prefix"]:
            raise ValueError("Câmara edition belongs to another catalogue")
    page = sources._decode_publication(raw)
    portal_title = " ".join(re.findall(r"<title\b[^>]*>(.*?)</title\s*>", page, re.I | re.S))
    if portal_title and (
        re.search(r"republicação|retificação", portal_title, re.I)
        or (role == "compiled" and re.search(r"publicação original", portal_title, re.I))
        or (role == "original" and re.search(r"(?:texto|norma) atualizad[oa]", portal_title, re.I))
    ):
        raise ValueError("Câmara edition conflicts with publisher title")
    body = body_html(raw)
    doc = sources.parse_camara_html_document(body, {}, source_url=url, fetched_at=fetched_at, legin_layout=True)
    if (doc["number"].upper(), doc["date"], doc["doc_type"]) != (
            row["number"].upper(), row["date"], sources._SENADO_TIPO_TO_DOC_TYPE[row["type"]]):
        raise ValueError("Câmara publication identity mismatch")
    if role == "compiled" and not doc["consolidated"]:
        raise ValueError("Câmara edition is not verified as compiled")
    gaps = doc.setdefault("publication_gaps", [])
    if doc["articles"]:
        gaps.extend(_schedule_gaps(doc["text"]))
        numbers = [int(a["number"]) for a in doc["articles"] if a["number"].isdecimal()]
        for previous, current in zip(numbers, numbers[1:]):
            if current != previous + 1:
                gaps.append({"reason": "discontinuous_article_sequence", "before": str(previous), "after": str(current)})
        if doc["articles"][0]["number"] not in {"1", "único"}:
            gaps.append({"reason": "missing_first_article"})
        try:
            # A portal body starts at its own verified H1. Compare every
            # character, including an ementa that cites other dated acts.
            isolated_portal = body.lstrip().lower().startswith("<h1")
            verify_visible_body(body, isolated_portal, doc["text"], doc["articles"], doc["id"],
                                statutory_heading=doc["title"])
        except ValueError:
            gaps.append({"reason": "visible_publication_text_differs"})
    gaps.extend({"reason": "catalogue_annex_requires_verification", "url": link} for link in sorted(set(annex_urls)))
    if gaps:
        doc["availability"] = "metadata_only"
    else:
        doc.pop("publication_gaps")
    doc["capture"]["sha256"] = sha256(raw).hexdigest()
    return doc
