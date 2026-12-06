"""Audit publication text with libxml2's DOM; no ingestion parser or gap rules."""

import hashlib
import re
import unicodedata

from lxml import etree, html


ARTICLE = re.compile(
    r"^Art(?:igo)?\.?\s*(?:[-–—]\s*)?(?P<n>\d+(?:\.\d{3})*|[IVXLCDM]+)"
    r"(?:\s*[º°ª])?(?P<suffix>-[A-Z](?!\w))?(?=[\s.,:;º°ª()–—-]|$)", re.I,
)
STRUCTURE = re.compile(
    r"^(?:DISPOSI[ÇC][ÕO]ES (?:TRANSIT[ÓO]RIAS|FINAIS)$|SE[ÇC][AÃ]O$)|^(?:CAP[IÍ]TULO|T[IÍ]TULO|SE[ÇC][AÃ]O|SUBSE[ÇC][AÃ]O|LIVRO|PARTE)\s+(?:[IVXLCDM0-9]+|[ÚU]NIC[OA])\b",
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


DATELINE = re.compile(
    r"^(?:EM F[ÉE] DO QUE|EM TESTEMUNHO DO QUE|FEIT[OA] EM |PELO GOVERNO |\(GUIA N[º°.]|"
    r"(?:Bras[ií]lia(?:[\s(.,-]*D\.?F\.?\)?)?|Rio de Janeiro|Senado Federal|Congresso Nacional|"
    r"C[âa]mara dos Deputados|Pal[áa]cio (?:do Planalto|do Congresso Nacional))[\s,;-]+"
    r"(?:(?:em|de) )?\d)", re.I,
)
ELISION = re.compile(r"^[\s.º°ª:;,‐–—-]*$")
ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def ordinal(number):
    if number.isdecimal():
        return int(number)
    if set(number) <= ROMAN.keys():
        values = [ROMAN[ch] for ch in number] + [0]
        return sum(-a if a < b else a for a, b in zip(values, values[1:]))
    return None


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
    quoted_amendment = False
    quote_closes_at = -1
    source_gaps = []
    for i, line in enumerate(lines):
        match = ARTICLE.match(line)
        if re.match(r'^[“"«]Art(?:igo)?\.', line, re.I):
            quoted_amendment = True
            # A quoted provision may have precisely the number of the next
            # operative article. Locate its closing delimiter independently.
            quote_closes_at = -1
            for k in range(i + 1, len(lines)):
                if re.match(r'^[“"«]Art(?:igo)?\.', lines[k], re.I):
                    break
                if re.search(r'[”"»]\.?$', lines[k]):
                    quote_closes_at = k
                    break
            if re.search(r'[”"»]\.?$', line[1:]):
                quoted_amendment = False
            continue
        if quoted_amendment:
            if re.search(r'[”"»]\.?$', line):
                quoted_amendment = False
                continue
            if (i > quote_closes_at and match and boundaries and boundaries[-1][1].isdigit() and
                    match["n"] == str(int(boundaries[-1][1]) + 1)):
                source_gaps.append({"kind": "ambiguous_unclosed_amendment_quote"})
                quoted_amendment = False
            else:
                continue
        if match:
            number = match["n"].replace(".", "") + (match["suffix"] or "")
            boundaries.append((i, number.upper()))
    if not boundaries:
        return {**result, "status": "unreviewable", "reason": "no independently recognized article"}
    # Reviewed attachment rows are separately assessed. Only trim a literal
    # suffix, so an embedded occurrence cannot conceal a missing publication tail.
    rows = candidate["articles"]
    first_attachment = next((i for i, row in enumerate(rows)
                             if "transcription_sha256" in row or row["number"].startswith("anexo-fonte-")), len(rows))
    indexed = rows[:first_attachment]
    supplemental = rows[first_attachment:]
    body = candidate["text"]
    if supplemental:
        seen = set()
        statute_text = {compact(row["text"]) for row in indexed}
        valid = True
        for i, row in enumerate(supplemental, 1):
            transcript = row.get("transcription_sha256", "")
            if (row["number"] != f"anexo-fonte-{i}" or not row["text"].strip()
                    or compact(row["text"]) in statute_text or transcript in seen
                    or not re.fullmatch(r"[a-f0-9]{64}", transcript)
                    or not re.fullmatch(r"[a-f0-9]{64}", row.get("source_sha256", ""))
                    or not re.fullmatch(r"https?://[\w.-]+/\S+", row.get("source_url", ""))):
                valid = False
            seen.add(transcript)
        suffix = "\n\n" + "\n\n".join(row["text"] for row in supplemental)
        if valid and body.endswith(suffix):
            body = body[:-len(suffix)]
            source_gaps.append({"kind": "supplemental_rows_require_external_authentication"})
        else:
            findings.append({"kind": "invalid_attachment_rows", "candidate_rows": len(supplemental)})
    body = compact(body)
    source = compact("".join(lines))
    if source != body:
        pos = next((i for i, (s, c) in enumerate(zip(source, body)) if s != c), min(len(source), len(body)))
        findings.append({"kind": "publication_text", "offset": pos,
                         "original": source[pos:pos + 90], "candidate": body[pos:pos + 90]})
    numbers = [n for _, n in boundaries]
    if quoted_amendment:
        source_gaps.append({"kind": "unclosed_amendment_quote"})
    if numbers[0] not in {"1", "I"}:
        source_gaps.append({"kind": "initial_number", "number": numbers[0]})
    for (left, previous), (right, current) in zip(boundaries, boundaries[1:]):
        a, b = ordinal(previous), ordinal(current)
        if previous.isdecimal() == current.isdecimal() and a is not None and b is not None and b > a + 1:
            source_gaps.append({
                "kind": "number_gap", "before": previous, "after": current,
                "before_line": left + 1, "before_heading": lines[left][:160],
                "after_line": right + 1, "after_heading": lines[right][:160],
            })
    if not re.search(rb"</html\s*>", raw, re.I):
        source_gaps.append({"kind": "unclosed_publication"})
    operative = None
    for j, (start, number) in enumerate(boundaries):
        end = boundaries[j + 1][0] if j + 1 < len(boundaries) else len(lines)
        portion = []
        for line in lines[start:end]:
            if DATELINE.match(line) or ANNEX_HEADING.fullmatch(line) or STRUCTURE.match(line):
                break
            portion.append(line)
        operative = portion[-1] if portion else None
        heading = ARTICLE.match(portion[0])
        if ELISION.fullmatch("".join([portion[0][heading.end():], *portion[1:]])):
            source_gaps.append({"kind": "empty_or_elided_article", "number": number})

    if operative == lines[-1] and not re.search(r'[.!?…”»")][”»")]*$', operative):
        source_gaps.append({"kind": "unterminated_operative_tail"})

    observed = [row["number"] for row in indexed]
    # Align on both the article label and original heading. A quoted "Art. 2"
    # can otherwise impersonate the genuine Art. 2 later in the same act.
    anchors = []
    cursor = 0
    for start, number in boundaries:
        heading = compact(lines[start])
        position = next((i for i in range(cursor, len(indexed))
                         if indexed[i]["number"] == number and compact(indexed[i]["text"]).startswith(heading)), None)
        if position is None:
            break
        anchors.append(position)
        cursor = position + 1
    if observed != numbers:
        category = "index_overcount" if len(anchors) == len(boundaries) else "index_mismatch"
        findings.append({"kind": "article_sequence", "category": category,
                         "original": numbers, "candidate": observed})
    if observed == numbers:
        anchors = list(range(len(numbers)))
    if len(anchors) == len(boundaries):
        for j, (start, number) in enumerate(boundaries):
            end = boundaries[j + 1][0] if j + 1 < len(boundaries) else len(lines)
            span = lines[start:end]
            for k, line in enumerate(span[1:], 1):
                if ANNEX_HEADING.fullmatch(line):
                    span = span[:k]
                    break
            span = [line for line in span if not STRUCTURE.match(line)]
            expected = compact("".join(span))
            stop = anchors[j + 1] if j + 1 < len(anchors) else len(indexed)
            article_rows = indexed[anchors[j]:stop]
            actual = compact("".join(row["text"] for row in article_rows))
            if actual != expected:
                findings.append({"kind": "article_span", "index": j, "number": number,
                                 "source_start": span[0][:90], "source_end": span[-1][-100:],
                                 "candidate_end": article_rows[-1]["text"][-100:]})
    cells = []
    cell_starts = {}
    position = 0
    for event, node in etree.iterwalk(root, events=("start", "end")):
        if event == "start":
            if node.tag in {"td", "th"}:
                cell_starts[node] = position
            value = compact(node.text or "")
        else:
            if node in cell_starts:
                offset = cell_starts.pop(node)
                cell = source[offset:position]
                if cell:
                    cells.append(cell)
                    if cell != body[offset:position]:
                        findings.append({"kind": "table_cell", "index": len(cells) - 1, "original": cell[:120]})
            value = compact(node.tail or "") if node is not root else ""
        if position == 0:
            value = value.lstrip("\ufeff")
        position += len(value)
    status = "mismatch" if findings else "unreviewable" if source_gaps else "matched"
    result.update(status=status, article_count=len(numbers), source_gaps=source_gaps,
                  last_operative_line=operative,
                  first_article=numbers[0], last_article=numbers[-1], last_line=lines[-1][-160:],
                  source_body_sha256=digest(source), candidate_body_sha256=digest(body),
                  nonempty_table_cells=len(cells), table_cells_sha256=digest("\0".join(cells)))
    return result
