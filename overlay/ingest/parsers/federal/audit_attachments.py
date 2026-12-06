"""Audit attachment evidence directly in the archived publisher document, offline."""
from __future__ import annotations

import base64
import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

WORDS = re.compile(
    r"\b(anex[oa]s?|apêndices?|adendos?|tabelas?|quadros?|mapas?|figuras?|"
    r"fac[ -]?s[íi]miles?|plantas?|croquis|formulários?|gráficos?|organogramas?|"
    r"apens[oa]s?|parte integrante|desenhos?|planilhas?|leiautes?|layouts?|"
    r"com (?:este|esta|ele|ela) baixam?|baixam? com (?:este|esta|ele|ela)|"
    r"acompanham? (?:este|esta|o presente|a presente|a mencionada|o mencionado)|"
    r"(?:a este|a esta) acompanha[m]?|fotografias?|diagramas?|ilustrações|ilustração|em anexo|em separado|"
    r"vide original|ver original|não reproduzid[oa]s?)\b", re.I,
)
NUMBER = r"(?:[IVXLCDM]+|\d+|[ÚU]NICO)"
HEADING = re.compile(rf"(anexo|apêndice|tabelas?|quadro|mapa|figura)\s*({NUMBER})?[. :–-]*", re.I)
ANNEX_IDS = re.compile(rf"\banex[oa]s?\s+({NUMBER}\b(?:\s*(?:,|e|a)\s*{NUMBER}\b)*)", re.I)
PLACEHOLDER = re.compile(r"<<\s*[^<>\n]{1,180}>+")
MEDIA = {"img": "src", "v:imagedata": "src", "image": "href", "object": "data",
         "iframe": "src", "embed": "src", "source": "src"}
BLOCK = {"p", "div", "td", "th", "tr", "li", "h1", "h2", "h3", "br", "a"}
EXT = re.compile(r"\.(?:pdf|png|jpe?g|tiff?|bmp|gif|svg|webp|zip|docx?|xlsx?|ods)$", re.I)
# Publication mastheads: two byte-identical representations of the Brazilian arms.
ARMS = {"9c100ccc89a78f885e7a3509d583648c681106c08fba4a73038003492dc27424",
        "3b55666043cb13efec43565bf2815ca8e64de431f96564f09ae4d6ec65eb43f2"}


def _norm(s):
    return " ".join(s.casefold().split())


class _Publication(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.lines = []
        self.media = []
        self.anchor = None

    def flush(self):
        line = " ".join("".join(self.parts).split())
        if line:
            self.lines.append(line)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)
        if self.anchor is not None:
            self.anchor[1].append(data)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in BLOCK:
            self.flush()
        if tag == "a":
            self.anchor = (attrs.get("href", ""), [attrs.get("title") or ""])
        if tag in MEDIA:
            self.media.append((tag, attrs.get(MEDIA[tag]) or attrs.get("xlink:href") or "",
                               attrs.get("alt") or attrs.get("title") or ""))

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor:
            href, parts = self.anchor
            label = " ".join("".join(parts).split())
            if (WORDS.search(label + " " + href) or EXT.search(urlsplit(href).path)
                    or re.search(r"\b(?:original|fac.s.mile)\b", label, re.I)):
                self.media.append(("link", href, label))
            self.anchor = None
        if tag in BLOCK:
            self.flush()


def _read_attachment(url, original, archive):
    if url.lower().startswith("data:"):
        scheme, data = url.split(",", 1)
        if scheme.lower().endswith(";base64"):
            return base64.b64decode("".join(data.split()), validate=True)
        raise ValueError("unsupported embedded encoding")
    if archive:
        key = hashlib.sha256((original + "\n" + url).encode()).hexdigest()
        ref = json.loads((archive / "references" / (key + ".json")).read_bytes())
        sha = ref["sha256"]
        if re.fullmatch("[a-f0-9]{64}", sha) and ref["source_url"] == url:
            data = (archive / "blobs" / sha[:2] / sha).read_bytes()
            if hashlib.sha256(data).hexdigest() == sha:
                return data
    raise ValueError("no authenticated linked asset")


def _staff_membership(line, mark):
    before, after = line[:mark.start()], line[mark.end():]
    if mark[0].casefold() == "quadros":
        return bool(re.search(r"(?:integrantes de seus|pessoas estranhas aos) $", before, re.I))
    if mark[0].casefold() != "quadro":
        return False
    return bool(
        (re.search(r"oficial[-‑]general do $", before, re.I)
         and re.match(r" de médicos do corpo de saúde da marinha\b", after, re.I))
        or (re.search(r"cada corpo ou $", before, re.I)
            and re.match(r" da respectiva força\b", after, re.I))
    )


def _map_sheet_source(line, mark):
    """Recognize cartography credited in a perimeter's terminal source list."""
    citation = re.search(r"\(fontes? de referência:\s*([^()]+)\)\.?$", line, re.I)
    if not citation or not citation.start(1) <= mark.start() < citation.end(1):
        return False
    sources = citation[1]
    return bool(
        re.match(r"(?:plantas? (?:da |de demarcação|topográfica)|mapas? (?:topográficos?|geral do loteamento))\b",
                 line[mark.start():], re.I)
        and re.search(r"\b(?:IBGE|DSG|Diretoria de Serviços Geográficos do Brasil|MME|RADAMBRASIL)\b", sources, re.I)
        and re.search(r"\bfolhas?[ ,–-]+(?:n[º°]\s*)?(?=[A-Z0-9.\-]*\d)[A-Z0-9]+(?:[.\-][A-Z0-9]+)*\b", sources, re.I)
        and re.search(r"\bescala (?:de )?1\s*:\s*\d+(?:\.\d{3})*\b", sources, re.I)
        and not re.search(r"\b(?:anex\w*|apens\w*|acompanha\w*|integra\w*|presente decreto)\b", sources, re.I)
    )


def _survey_source(line, mark):
    """Identify a credited survey used to write the perimeter description."""
    if mark[0].casefold() != "planta":
        return False
    before, after = line[:mark.start()], line[mark.end():]
    if re.search(r"descrição técnica baseia-se na $", before, re.I):
        return bool(re.fullmatch(
            r" n[º°] [A-Z0-9]+(?:[./-][A-Z0-9]+)+, de \d{1,2}-\d{1,2}-\d{2,4}, elaborada pela [A-Z]{2,}\.",
            after,
        ))
    if not re.search(r"\(fontes? de referência: $", before, re.I):
        return False
    return bool(re.match(
        r" (?:fornecida pelo proprietário e Foto n[°º]\s*[\d.]+(?: [A-Z0-9 -]+ Projeto \d+ [A-Z0-9 -]+)?\)\.?$|"
        r"do imóvel elaborada pelo RT [A-ZÀ-Ÿ][\w-]+(?: (?:d[aeo]s?|[A-ZÀ-Ÿ][\w-]+)){1,8}\)\.?$|"
        r"fornecida pelo Projeto Fundiário [^().,;]{3,80}, resultante dos trabalhos de medição e demarcação\.)",
        after,
    ))


def _joined_proceeding(line, mark):
    if mark[0].casefold() != "apenso":
        return False
    docket = r"n[º°]\s*\d{2}\.\d{3}\.\d{6}/\d{2,4}"
    return bool(
        re.search(rf"\bprocessos [a-z]{{2,8}} {docket} e, em $", line[:mark.start()], re.I)
        and re.match(rf", {docket}(?=[,.;\s]|$)", line[mark.end():], re.I)
    )


def _external(line, marks):
    """Close only references with an explicit external instrument or custodian."""
    patterns = (
        r"^acompanham? a mencionada portaria [A-Z]{2,6} n[º°]\s*\d+/\d{2,4}\b",
        rf"^anex[oa]s?(?:\s+{NUMBER})?\s+(?:(?:da|do|ao)\s+(?:lei|decreto(?:-lei)?)\s+n[º°o.]|ao orçamento geral da união)",
        r"^em anexo ao orçamento geral da união\b",
        r"^planta [A-Z]{2}-[0-9]+(?:[.-][0-9]+)+-[A-Z]+ [0-9]+, constante proc\. "
        r"MME n[°º]\s*\d{5}\.\d{6}/\d{2}-\d{2}\b",
        r"^planta(?: [A-Z]{2}-[0-9]+(?:[.-][0-9]+)+-[A-Z]+ [0-9]+)? constante do processo "
        r"(?:MME|PRONI) n[°º]\s*\d{5}\.\d{6}/\d{2}-\d{2}\b",
        # A period inside the publisher's drawing number is not a sentence break.
        r"^planta de situação n[°º]\s*[A-Z0-9]+(?:[./-][A-Z0-9]+)*"
        r"(?:\s*-\s*[A-ZÀ-Ÿ0-9/-]+)?(?: \(folhas [0-9/ a]+\))?,\s*"
        r"aprovadas? mediante ato do diretor da divisão\b",
        r"^plantas? de situação[^.;]{0,140}(?:aprovad[oa]s? mediante ato|constantes? do processo)",
    )
    return all(
        _joined_proceeding(line, m) or _map_sheet_source(line, m) or _survey_source(line, m)
        or any(re.search(pattern, line[m.start():], re.I) for pattern in patterns)
        for m in marks
    )


def _missing_lines(lines, body, start):
    missing = []
    for line in lines:
        needle = _norm(line)
        found = body.find(needle, start)
        if found < 0:
            missing.append(line)
        else:
            start = found + len(needle)
    return missing


def audit_attachments(html: bytes, candidate: dict, *, source_url: str,
                      annex_root: Path | None = None) -> dict:
    """Record each lexical reference and media element, including unresolved ones.

    An ambiguous prose reference or a scan lacking independent reviewed text is
    inconclusive. An absent line from a printed inline schedule is comparable.
    """
    source = html.decode("utf-8-sig")
    # The Senate viewer embeds a second complete HTML document. Câmara's capture
    # is a single document. Ignore external viewer navigation and stylesheet text.
    roots = list(re.finditer(r"<html\b", source, re.I))
    if roots:
        source = re.split(r"</html\s*>", source[roots[-1].start():], maxsplit=1, flags=re.I)[0]
    body = re.search(r"<body\b[^>]*>(.*?)(?:</body\s*>|$)", source, re.I | re.S)
    if body:
        source = body[1]
    reader = _Publication()
    reader.feed(source)
    reader.close()
    reader.flush()

    refs, defects, gaps = [], [], []
    body_text = _norm(candidate.get("text") or "")
    supplemented = any(a.get("source_sha256") for a in candidate["articles"])
    signature = next((i for i, v in enumerate(reader.lines) if re.match(r"Brasília[, -]", v, re.I)
                      and "república" in v.casefold()), None)
    signature_end = (signature is not None and len(reader.lines) - signature <= 6 and
                     all(re.fullmatch(r"[\wÀ-ÿ. ’'-]{2,78}", v) for v in reader.lines[signature + 1:]))
    headings = {}
    for i, line in enumerate(reader.lines):
        match = HEADING.fullmatch(line)
        if match:
            headings[i] = (match[1].casefold(), (match[2] or "").casefold())
    for i, line in enumerate(reader.lines):
        marks = list(WORDS.finditer(line))
        placeholders = list(PLACEHOLDER.finditer(line))
        if not marks and not placeholders:
            continue
        entry = {"line": i + 1, "text": line, "terms": [m[0] for m in marks]}
        refs.append(entry)
        if placeholders:
            entry["kind"] = "publisher_placeholder"
            gaps.append({"line": i + 1, "reason": "placeholder requires independently matched supplement"})
        elif i in headings:
            entry["kind"] = "printed_heading"
            following = reader.lines[i + 1:i + 2]
            boundary = not following or i + 1 in headings or re.match(
                r"(?:A Secretaria.Geral .* depositária|Em fé do que|Pelo Governo|Brasília[, -])",
                following[0], re.I)
            if re.fullmatch(r"TABELAS?[.: ]*", line, re.I) and boundary:
                if supplemented or reader.media:
                    gaps.append({"line": i + 1, "reason": "empty table slot requires matching attachment"})
                else:
                    defects.append({"line": i + 1, "reason": "empty table slot without supplement",
                                    "next_line": following[0] if following else None})
                continue
            end = next((j for j in headings if j > i), len(reader.lines))
            content = [v for v in reader.lines[i + 1:end] if not PLACEHOLDER.search(v)]
            # A linked facsimile label by itself supplies no printed text.
            link_labels = {label for _, _, label in reader.media if label}
            content = [v for v in content if v not in link_labels]
            if not content:
                gaps.append({"line": i + 1, "reason": "empty printed annex"})
            else:
                heading_start = body_text.find(_norm(line))
                missing = _missing_lines(content, body_text, max(heading_start, 0))
                if missing:
                    defects.append({"line": i + 1, "reason": "printed annex lines absent from body",
                                    "missing": missing})
        else:
            entry["kind"] = "prose"
            instrument = re.search(r"\b(estatutos?|regulamento|protocolo|ata de retificação)\b", line, re.I)
            accompanies = re.search(r"acompanham? (?:este|esta|[oa] presente) |"
                                    r"(?:a este|a esta) acompanha|apens[oa] por cópia ao pre\xad?sente|"
                                    r"\bem apens[oa]\b|\bprotocolo apenso\b|"
                                    r"com (?:este|esta|ele|ela) baixam?|baixam? com (?:este|esta|ele|ela)",
                                    line, re.I)
            if instrument and accompanies and signature is not None and i < signature:
                name = instrument[1].casefold()
                printed = next((j for j in range(signature + 1, len(reader.lines))
                                if (name in reader.lines[j].casefold() and
                                    (reader.lines[j].startswith(name.upper()) or
                                     (len(reader.lines[j]) <= 150 and
                                      not re.match(r"(?:Art\.|Artigo)\s", reader.lines[j], re.I))))), None)
                if printed is None and signature_end and not supplemented and not reader.media:
                    defects.append({"line": i + 1, "reason": "accompanying instrument absent after signature",
                                    "missing": name})
                    continue
                if printed is not None:
                    entry["printed_line"] = printed + 1
                    position = body_text.find(_norm(reader.lines[printed]))
                    if position >= 0 and len(reader.lines) > printed + 1:
                        missing = _missing_lines(reader.lines[printed:], body_text, position)
                        if missing:
                            gaps.append({"line": printed + 1, "reason": "accompanying text requires reconciliation",
                                         "unmatched_lines": missing})
                            continue
                        # Other terms on this line still need their own evidence.
                        if len(marks) == 1:
                            entry["kind"] = "printed_accompanying_instrument"
                            continue
            numbered = list(ANNEX_IDS.finditer(line))
            ids = [n.casefold() for m in numbered
                   for n in re.findall(rf"\b{NUMBER}\b", m[1], re.I)]
            if all(_staff_membership(line, mark) for mark in marks):
                entry["kind"] = "staff_membership"
                continue
            if _external(line, marks):
                entry["kind"] = "external_reference"
                continue
            explicit_own = any(re.match(r"\s+(?:deste|desta|do presente|da presente)\s+"
                                        r"(?:decreto|lei|protocolo|regulamento)\b",
                                        line[m.end():], re.I) for m in numbered)
            if (explicit_own and ids and not headings and signature_end and not supplemented
                    and not reader.media and not re.search(r"<table\b", source, re.I)):
                defects.append({"line": i + 1, "reason": "act requires numbered annexes but ends at signatures",
                                "missing": ids})
                continue
            # Only an explicit one-to-one numbered reference can be closed by
            # an inline heading. Ranges and other attachment terms need review.
            if (not ids or any(("anexo", n) not in headings.values() for n in ids)
                    or re.search(rf"\b{NUMBER}\s+a\s+{NUMBER}\b", line, re.I)
                    or {m.start() for m in marks} != {m.start() for m in numbered}):
                gaps.append({"line": i + 1, "reason": "unresolved prose reference"})
    original = hashlib.sha256(html).hexdigest()
    for tag, target, label in reader.media:
        url = urljoin(source_url, target) if target else ""
        embedded = url.lower().startswith("data:")
        entry = {"kind": tag, "url": "embedded" if embedded else url, "label": label}
        refs.append(entry)
        try:
            data = _read_attachment(url, original, annex_root)
        except (ValueError, OSError, KeyError):
            gaps.append({"reference": len(refs), "reason": "attachment bytes unavailable or invalid"})
            continue
        sha = hashlib.sha256(data).hexdigest()
        entry["sha256"] = sha
        if sha in ARMS:
            entry["role"] = "masthead"
            continue
        # A matching blob alone says nothing about whether the candidate
        # contains what was printed. Compare reviewed text for recognized scans.
        reviewed = Path(__file__).with_name("reviewed")
        files = json.loads((reviewed / "manifest.json").read_bytes())["assets"].get(sha, [])
        if not files:
            gaps.append({"reference": len(refs), "reason": "facsimile requires independent transcription"})
            continue
        for filename in files:
            expected = _norm((reviewed / filename).read_text())
            if not any(expected == _norm(a["text"]) for a in candidate["articles"]):
                defects.append({"reference": len(refs), "reason": "reviewed facsimile passage missing",
                                "transcription": filename})
    return {"status": "defect" if defects else "unreviewable" if gaps else "reviewed",
            "references": refs, "defects": defects, "gaps": gaps}
