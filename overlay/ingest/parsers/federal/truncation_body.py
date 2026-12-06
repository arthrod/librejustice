"""Audit publication text with libxml2's DOM; no ingestion parser or gap rules."""

import hashlib
import re
import unicodedata

from lxml import etree, html


ARTICLE = re.compile(
    r"^Art(?:igo)?\.?\s*(?P<n>\d+(?:\.\d{3})*|[IVXLCDM]+)"
    r"(?:\s*[º°ª])?(?P<suffix>-[A-Z](?!\w))?(?=[\s.,:;º°ª()–—-]|$)", re.I,
)
STRUCTURE = re.compile(
    r"^(?:CAP[IÍ]TULO|T[IÍ]TULO|SE[ÇC][AÃ]O|SUBSE[ÇC][AÃ]O|LIVRO|PARTE)\s+(?:[IVXLCDM0-9]+|[ÚU]NIC[OA])\b",
    re.I,
)
ANNEX_HEADING = re.compile(r"^ANEX[OA]S?(?:\s+[IVXLCDM0-9]+)?(?:\s*[-–—:].*)?$", re.I)
BREAK = set("p div dir li pre br h1 h2 h3 h4 h5 h6 tr td th".split())


def compact(value):
    # Word's spans frequently split words. Keep accents, punctuation, and case.
    return "".join(unicodedata.normalize("NFC", value).split())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def lines_of(root):
    chunks = []
    for event, node in etree.iterwalk(root, events=("start", "end")):
        if event == "start":
            if node.tag in BREAK:
                chunks.append("\n")
            chunks.append(re.sub(r"\s+", " ", node.text or ""))
        else:
            if node.tag in BREAK:
                chunks.append("\n")
            chunks.append(re.sub(r"\s+", " ", node.tail or "") if node is not root else "")
    return [" ".join(s.split()) for s in "".join(chunks).splitlines() if s.strip()]


def publication_dom(raw):
    root = html.document_fromstring(raw.decode("utf-8-sig"))
    containers = root.xpath('//*[@id="conteudoPrincipal"]')
    if containers:
        if len(containers) != 1:
            raise ValueError("ambiguous Senate publication container")
        root = containers[0]
        for node in root.xpath('.//*[@role="alert"] | .//*[contains(concat(" ", @class, " "), " tela ")]'):
            node.drop_tree()
    else:
        root = root.find("body")
        if root is None:
            raise ValueError("missing body")
        if root.xpath(".//nav | .//footer | .//header"):
            raise ValueError("standalone publisher layout requires review")
    for node in root.xpath(".//style | .//script | .//head | .//title | .//noscript | .//comment()"):
        # Comment nodes do not implement HtmlElement.drop_tree.
        if isinstance(node.tag, str):
            node.drop_tree()
        else:
            parent = node.getparent()
            previous = node.getprevious()
            if previous is None:
                parent.text = (parent.text or "") + (node.tail or "")
            else:
                previous.tail = (previous.tail or "") + (node.tail or "")
            parent.remove(node)
    return root


def compare_body(raw, candidate):
    """Compare the source body, indexed article spans and ordered table cells."""
    findings = []
    result = {"findings": findings}
    try:
        root = publication_dom(raw)
    except (UnicodeError, ValueError, etree.ParserError) as error:
        return {**result, "status": "unreviewable", "reason": str(error)}
    lines = lines_of(root)
    if lines:
        lines[0] = lines[0].lstrip("\ufeff").strip()
    lines = [s for s in lines if s]
    boundaries = []
    for i, line in enumerate(lines):
        match = ARTICLE.match(line)
        if match:
            number = match["n"].replace(".", "") + (match["suffix"] or "")
            boundaries.append((i, number.upper()))
    if not boundaries:
        return {**result, "status": "unreviewable", "reason": "no independently recognized article"}
    # Reviewed attachment rows are separately assessed. Only trim a literal
    # suffix, so an embedded occurrence cannot conceal a missing publication tail.
    rows = candidate["articles"]
    body = compact(candidate["text"])
    for row in reversed(rows):
        if "transcription_sha256" in row:
            body = body.removesuffix(compact(row["text"]))
    indexed = [row for row in rows if "transcription_sha256" not in row]
    source = compact("".join(lines))
    if source != body:
        pos = next((i for i, (s, c) in enumerate(zip(source, body)) if s != c), min(len(source), len(body)))
        findings.append({"kind": "publication_text", "offset": pos,
                         "original": source[pos:pos + 90], "candidate": body[pos:pos + 90]})
    numbers = [n for _, n in boundaries]
    observed = [row["number"] for row in indexed]
    if observed != numbers:
        findings.append({"kind": "article_sequence", "original": numbers, "candidate": observed})
    else:
        for j, ((start, number), row) in enumerate(zip(boundaries, indexed)):
            end = boundaries[j + 1][0] if j + 1 < len(boundaries) else len(lines)
            span = lines[start:end]
            # Independent endpoints exclude a following structural heading or
            # separately headed annex. The whole-document comparison covers them.
            for k, line in enumerate(span[1:], 1):
                if STRUCTURE.match(line) or ANNEX_HEADING.fullmatch(line):
                    span = span[:k]
                    break
            expected = compact("".join(span))
            actual = compact(row["text"])
            if actual != expected:
                findings.append({"kind": "article_span", "index": j, "number": number,
                                 "source_start": span[0][:90], "source_end": span[-1][-100:],
                                 "candidate_end": row["text"][-100:]})
    cells = []
    cursor = 0
    for node in root.xpath(".//td[not(.//td or .//th)] | .//th[not(.//td or .//th)]"):
        value = compact(node.text_content())
        if not value:
            continue
        cells.append(value)
        # Anchor the cell at its original character offset; equal figures in
        # adjacent cells or elsewhere in the act cannot substitute for it.
        offset = source.find(value, cursor)
        if offset < 0 or body[offset:offset + len(value)] != value:
            findings.append({"kind": "table_cell", "index": len(cells) - 1, "original": value[:120]})
        if offset >= 0:
            cursor = offset + len(value)
    result.update(status="mismatch" if findings else "matched", article_count=len(numbers),
                  first_article=numbers[0], last_article=numbers[-1], last_line=lines[-1][-160:],
                  source_body_sha256=digest(source), candidate_body_sha256=digest(body),
                  nonempty_table_cells=len(cells), table_cells_sha256=digest("\0".join(cells)))
    return result
