"""Compare independently fetched ALESP bytes with a frozen act, offline."""
from collections import Counter
import hashlib
import re
import subprocess
import unicodedata
from urllib.parse import urljoin, urlsplit

from overlay.ingest.core.runner import IncompleteInventoryError
from overlay.ingest.parsers.sp_estadual.alesp import _AlespHTMLParser, _extract_title_meta, _TITLE_ACT_RE
from overlay.ingest.parsers.sp_estadual.normalize import ActBody, decode_html, normalize, subject_key
from overlay.ingest.parsers.sp_estadual.strike import StrikeMarkup


def canonical(text):
    """Only Unicode canonical equivalence and whitespace are insignificant."""
    return " ".join(unicodedata.normalize("NFC", text).split())


def difference(frozen, fresh):
    # Linear even for multi-megabyte budgets. Preserve short localized evidence
    # and identify the entire changed span in both archived texts.
    start = next((i for i, pair in enumerate(zip(frozen, fresh)) if pair[0] != pair[1]),
                 min(len(frozen), len(fresh)))
    tail = 0
    while tail < min(len(frozen), len(fresh)) - start and frozen[-tail - 1] == fresh[-tail - 1]:
        tail += 1
    return {
        "first_different_character": start,
        "frozen_end": len(frozen) - tail,
        "fresh_end": len(fresh) - tail,
        "frozen_context": frozen[max(0, start - 64):start + 112],
        "fresh_context": fresh[max(0, start - 64):start + 112],
    }


class IncludeDeleted(StrikeMarkup):
    """For the documentary view only, retain words the publisher struck out."""

    @property
    def struck(self):
        return False


def documentary_text(html):
    parser = ActBody()
    parser.strikes = IncludeDeleted()
    parser.feed(html)
    parser.close()
    if parser.attachments or parser.ambiguous or not parser.complete:
        return None
    return "\n".join(" ".join(line.split()) for line in "".join(parser.body).splitlines() if line.strip())


def compilation_link(html, url):
    """Only accept a labelled same-act sibling as evidence of a documentary edition."""
    name = urlsplit(url).path.rsplit("/", 1)[-1]
    if name.startswith("compilacao-"):
        return None
    expected = urljoin(url, "compilacao-" + name)
    for match in re.finditer(r"""<a\s+[^>]*?href=["']([^"']+)["'][^>]*>\s*Texto\s+compilado\s*</a>""",
                             html[:32000], re.I):
        if urljoin(url, match[1]) == expected:
            return expected
    return None


def status_notice(text, ementa, html):
    """Identify a whole-act status notice when every unstruck line is accounted for."""
    lines = Counter(subject_key(line) for line in text.splitlines())
    repeal = re.compile(r"^(?:norma )?revogad[oa]\b")
    invalidation = re.compile(
        r"^(?:(?:lei|norma|resolucao|decreto) )?declarad[oa] inconstitucional "
        r"(?:em \d{2} \d{2} \d{4} |com efeitos ex (?:tunc|nunc) )?"
        r"pelo (?:supremo tribunal federal|stf|tribunal de justica)\b"
    )
    suspension = re.compile(r"^(?:lei|norma|resolucao|decreto) com execucao suspensa "
                            r"por inconstitucionalidade pela resolucao do senado federal\b")
    has_repeal = any(repeal.match(line) for line in lines)
    if not has_repeal and not any(invalidation.match(line) for line in lines):
        return None
    for heading in ("", subject_key(ementa)):
        lines.pop(heading, None)
    remainder = {line: count for line, count in lines.items() if not (
        repeal.match(line) or line.startswith(("ultima atualizacao ", "atualizado ate ", "atualizada ate ",
                                               "projeto de lei n ", "projeto de lei no ",
                                               "projeto de resolucao n ", "projeto de resolucao no ")))}
    if not remainder:
        return "publisher_repeal_notice" if has_repeal else None
    if not all(invalidation.match(line) or suspension.match(line) for line in remainder):
        return None
    # Verify the annotation markup, allowing each instance only once. A
    # paragraph discussing a court case is itself part of the act.
    parser = _AlespHTMLParser()
    parser.feed(html)
    parser.close()
    notes = Counter()
    court_decision = False
    for block in parser.finish():
        if not block.is_editorial:
            continue
        key = subject_key(block.operative_text)
        if block.tag == "p" and block.operative_text.startswith(("-", "–", "—")):
            notes[key] += 1
            if invalidation.match(key):
                court_decision = True
        elif block.tag == "h1" and invalidation.match(key):
            notes[key] += 1
    if not all(notes[line] >= count for line, count in remainder.items()):
        return None
    if has_repeal:
        return "publisher_repeal_notice"
    return "publisher_invalidation_notice" if court_decision else None


def historical_provisions(text):
    for line in text.splitlines():
        if (re.match(r"^\s*art(?:igo)?\.?\s*(?:\d+[ºªo]?|[uú]nico)\b", line, re.I)
                and len(line.split()) >= 8):
            return True
    # Assembly orders often consist of an issuer and an unnumbered decision.
    decision = re.search(
        r"(?:mesa|presidente) da assembleia legislativa do estado de sao paulo"
        r"\b.{0,2500}?\b(?:resolve|decide|designa|nomeia|promulga)\b(.*)",
        subject_key(text),
    )
    return bool(decision and len(decision[1].split()) >= 12)


def text_hash(text):
    return hashlib.sha256(canonical(text).encode()).hexdigest()


def edition_views(parsed, raw, url, ementa, frozen_role, has_baseline):
    text = parsed["text"]
    if raw.startswith(b"%PDF-"):
        return {"fresh_text": text, "comparison_view": "publisher_pdf"}
    html = decode_html(raw)
    notice = status_notice(text, ementa, html)
    documentary = None
    if re.search(r"<(?:s|strike|del)\b|line-through", html, re.I):
        documentary = documentary_text(html)
    if not documentary or canonical(documentary) == canonical(text):
        if notice:
            raise ValueError(notice + "_only")
        return {"fresh_text": text, "comparison_view": "unstruck_publisher_text"}

    companion = compilation_link(html, url)
    if notice:
        # An annotated historical page can retain a complete repealed text in
        # its markup. Require an identified edition and actual statutory wording.
        if (not companion or not historical_provisions(documentary)
                or (has_baseline and frozen_role != "original_text")):
            raise ValueError(notice + "_only")
        return dict(fresh_text=documentary, comparison_view="historical_documentary_text",
                    alternate_text=text, alternate_view=notice,
                    alternate_normalized_sha256=text_hash(text), compilation_url=companion)
    return dict(fresh_text=text, comparison_view="unstruck_publisher_text",
                alternate_text=documentary, alternate_view="including_publisher_deletions",
                alternate_normalized_sha256=text_hash(documentary), compilation_url=companion)


def extract_publisher_act(identity, body, url, digest, signed_number, catalogue):
    try:
        return normalize(
            identity, body, url, digest, None, defer_pdf_ocr=False, catalog_number=signed_number,
            catalog_subject=subject_key(identity["text"]) if catalogue.get("unique_subject") else None,
            registered=catalogue.get("unique_registration", False),
        )
    except ValueError as exc:
        # At this point normalize has validated the caption, identity and
        # attachment scope. Older HTML uses div/br for the whole signed decree,
        # and "Artigo único" has no numeric marker for its article extractor.
        if str(exc) != "nonarticle_body_unverified" or identity["doc_type"] != "decreto.legislativo":
            raise
        parser = ActBody()
        parser.feed(decode_html(body))
        parser.close()
        lines = [" ".join(line.split()) for line in "".join(parser.body).splitlines() if line.strip()]
        if not (lines and "mesa da assembleia legislativa do estado de sao paulo" in subject_key(lines[0])
                and "promulga o seguinte decreto legislativo" in subject_key(lines[0])
                and any(re.match(r"^artigo [uú]nico\s*[-–—]", line, re.I)
                        and len(line.split()) >= 8 and subject_key(line) != subject_key(identity["text"])
                        for line in lines)
                and any(re.match(r"^a\)\s+.+[,–-]\s*presidente\b", line, re.I) for line in lines)):
            raise
        return dict(text="\n".join(lines), title=" ".join("".join(parser.heading).split()),
                    extraction_method="html_signed_single_article", capture={"role": "unclassified_text"})


def compare_body(frozen, body, *, url, content_type, catalogue=None):
    """Return comparison evidence. The caller archives raw bytes and fresh_text.

    The input row supplies identity. Its stored text and articles must never
    flow into extraction as a fallback or as the catalogue's ementa.
    """
    catalogue = catalogue or {}
    raw_sha = hashlib.sha256(body).hexdigest()
    doc = frozen or {}
    stored = canonical(doc.get("text") or "") if doc.get("availability") == "full_text" else ""
    result = {
        "fresh_body_sha256": raw_sha,
        "frozen_capture_sha256": (doc.get("capture") or {}).get("sha256"),
        "frozen_has_text": bool(stored),
        "frozen_normalized_sha256": hashlib.sha256(stored.encode()).hexdigest() if stored else None,
        "fresh_text": None,
    }
    keys = ("id", "id_norma", "doc_type", "number", "date")
    if any(not doc.get(k) for k in keys):
        return {**result, "status": "missing_frozen_text", "reason": "frozen_act_identity_unavailable"}
    try:
        media = (content_type or "").split(";")[0].strip().lower()
        if media not in {"text/html", "application/xhtml+xml"} and not body.startswith(b"%PDF-"):
            raise ValueError("unsupported_publisher_media")
        if urlsplit(url).path.strip("/").partition("/")[0] == "norma":
            raise ValueError("catalogue_page_without_independent_body")
        if doc.get("extraction_method") in {"reviewed_gazette_region", "bounded_gazette_segment"}:
            raise ValueError("gazette_act_boundaries_require_review")
        if stored and doc.get("attachment_captures"):
            raise ValueError("fresh_attachment_text_unverified")
        # For metadata rows the ementa helps exclude a repeated abstract.
        identity = {key: doc[key] for key in keys}
        identity["text"] = catalogue.get("ementa") or (
            doc.get("text") if doc.get("availability") == "metadata_only" else ""
        ) or ""
        complement = (catalogue.get("complement") or "").strip()
        signed_number = doc["number"]
        catalogue_number = (catalogue.get("number") or "").replace(".", "")
        if signed_number != "0" and signed_number == catalogue_number and re.fullmatch("[A-Za-z]+", complement):
            signed_number += "-" + complement
        parsed = extract_publisher_act(identity, body, url, raw_sha, signed_number, catalogue)
        if not body.startswith(b"%PDF-") and signed_number != doc["number"]:
            # Some signed headings omit "de" before the month or the year.
            # normalize already required the same ficha or a complete signed caption.
            printed = parsed["title"].replace(".", "")
            numbered = re.search(r"\bN[º°Oo]?\s*(\d+)\s*-\s*([A-Za-z]+)\b", printed, re.I)
            if not numbered or numbered[1] + "-" + numbered[2].upper() != signed_number.upper():
                raise ValueError("printed_complement_unverified")
        # The ingest parser can rely on a ficha link. A recognizable signed
        # caption that names a different act still excludes the page.
        if not body.startswith(b"%PDF-") and _TITLE_ACT_RE.match(parsed["title"]):
            kind, number, date = _extract_title_meta(parsed["title"])
            if kind != doc["doc_type"] or (number and number != doc["number"]) or (date and date != doc["date"]):
                raise ValueError("printed_heading_conflicts_with_sample")
        frozen_role = (doc.get("capture") or {}).get("role")
        views = edition_views(parsed, body, url, identity["text"], frozen_role, bool(stored))
    except (ValueError, IncompleteInventoryError, OSError, subprocess.TimeoutExpired, ImportError) as exc:
        return {**result, "status": "missing_fresh_text", "reason": str(exc)}
    result.update(views)
    text = views["fresh_text"]
    fresh = canonical(text)
    fresh_role = parsed["capture"]["role"]
    result.update(
        fresh_capture_role=fresh_role, frozen_capture_role=frozen_role,
        extraction_method=parsed["extraction_method"],
        fresh_normalized_sha256=hashlib.sha256(fresh.encode()).hexdigest(),
    )
    if not stored:
        return {**result, "status": "missing_frozen_text", "reason": "frozen_act_lacks_full_text"}
    if stored == fresh:
        reason = ("historical_documentary_text_equal" if views["comparison_view"] == "historical_documentary_text"
                  else "normalized_text_equal")
        return {**result, "status": "match", "reason": reason}

    if raw_sha == result["frozen_capture_sha256"]:
        reason = "same_capture_different_extraction"
    elif frozen_role in {"original_text", "consolidated_text"} and fresh_role != frozen_role:
        reason = "different_capture_and_role_labels"
    elif result["frozen_capture_sha256"]:
        reason = "different_capture_and_text"
    else:
        reason = "different_text_without_prior_capture_digest"
    triage = difference(stored, fresh)
    if (views.get("alternate_view") == "including_publisher_deletions"
            and result["frozen_normalized_sha256"] == views["alternate_normalized_sha256"]):
        triage["classification"] = "frozen_includes_publisher_deletions"
    else:
        triage["classification"] = reason
    return {**result, "status": "mismatch", "reason": reason, "triage": triage}
