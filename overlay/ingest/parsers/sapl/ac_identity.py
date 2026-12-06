"""Assess bytes from a frozen Acre original-text link, without network or OCR."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import unicodedata


MONTHS = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()
DATE = r"(\d{1,2})(?:o|º)?\s+de\s+(" + "|".join(MONTHS) + r")\s+(?:de\s+)?(\d{4})\b"
HEADING = re.compile(
    r"^[ \t]*(lei(?:\s+complementar(?:\s+consolidada)?|\s+ordinaria)?|emenda\s+constitucional)"
    r"\s+(?:n(?:umero|ro)?[.°ºo\s]*)?([\d.]*\d)\s*[,–-]?\s*(?:de\s+)?" + DATE,
    re.M,
)
ARTICLE = re.compile(r"^[ \t]*art(?:igo|\.)?\s*(\d+)(?:[º°o]|\b)", re.M)
CLOSING = re.compile(r"^[ \t]*(?:rio[ \t]+branco(?=[,\s]+(?:em\s+)?\d)|palacio rio branco|governador(?:a)? do estado|"
                     r"(?:sala|mesa diretora) das? sessoes|assembleia legislativa do estado do acre)\b", re.M)
STATE_ISSUER = re.compile(
    r"^[ \t]*(?:(?:o|a)\s+)?(?:(?:vice[- ])?governador(?:a)?|"
    r"(?:(?:presidente|mesa(?: diretora)?)\s+(?:da|do)\s+)?(?:assembleia legislativa|poder legislativo))"
    r"\s+do\s+estado\s+do\s+acre\b", re.M,
)
TYPES = {2: {"lei complementar"}, 3: {"lei", "lei ordinaria"}, 5: {"lei complementar consolidada"},
         6: {"emenda constitucional"}}


def _fold(text):
    return "".join(ch for ch in unicodedata.normalize("NFKD", text.lower())
                   if not unicodedata.combining(ch))


def _assess_text(row, text):
    folded = _fold(text)
    heading = HEADING.search(folded[:1200])
    if not heading:
        return "missing_source_identity", {}
    prefix = folded[:heading.start()].strip()
    if re.search(r"\b(?:anexo|diario oficial|projeto|justificativa|parecer|autografo|decreto)\b", prefix):
        return "attachment_or_other_publication", {}
    # Only letterhead before the title. Do not select a matching act inside a citation.
    if len(prefix) > 300 or re.search(r"\b(?:lei|art\.|emenda|resolucao)\b", prefix):
        return "ambiguous_source_identity", {}
    act_type, number, day, month, year = heading.groups()
    try:
        source_date = date(int(year), MONTHS.index(month) + 1, int(day)).isoformat()
        source_number = int(number.replace(".", ""))
        expected_number = int(str(row["numero"]).replace(".", ""))
    except (ValueError, KeyError):
        return "invalid_source_identity", {}
    evidence = {"heading": heading.group().strip(), "type": act_type, "number": source_number,
                "date": source_date}
    if (act_type not in TYPES.get(row["tipo"], set()) or source_number != expected_number
            or int(year) != row["ano"] or (row.get("data") and row["data"] != source_date)):
        return "mismatched_source_identity", evidence
    if not re.search(r"\bestado do acre\b", folded):
        return "unverified_jurisdiction_identity", evidence
    if len(list(HEADING.finditer(folded))) > 1:
        return "multiple_source_headings", evidence
    articles = list(ARTICLE.finditer(folded, heading.end()))
    if not articles:
        return "missing_operative_articles", evidence
    preamble = folded[heading.end():articles[0].start()]
    if not STATE_ISSUER.search(preamble):
        return "unverified_issuing_authority_identity", evidence
    evidence["identity_verified"] = True
    # Exclude explicit external references from the gap check, leaving source text intact.
    annex_context = re.sub(r"\btabela anexa a instrucao especial incra n[.o°\s]*\d+/\d+|\btabela price\b",
                          "", folded)
    annex_context = re.sub(
        r"\b(?:tabelas? constantes? dos? )?anexos? [ivxlcdm]+(?: e [ivxlcdm]+)* da lei"
        r"(?: complementar)? n[.o°\s]*(?P<number>\d[\d.]*\d|\d)\s*,?\s+de\s+" + DATE,
        lambda match: "" if int(match["number"].replace(".", "")) != expected_number else match[0],
        annex_context,
    )
    if re.search(r"\b(?:anex[oa]s?|apendices?|tabelas?|quadros? anexos?)\b|\ufffc", annex_context):
        return "attachment_or_table_requires_review", evidence
    if "\ufffd" in text or "\x00" in text:
        return "damaged_transcription", evidence
    if [int(m[1]) for m in articles] != list(range(1, len(articles) + 1)):
        return "incomplete_or_ambiguous_article_sequence", evidence
    end = CLOSING.search(folded, articles[-1].end())
    if not end or not all(
        len(re.findall(r"[a-z]{2,}", folded[m.end():stop])) >= 3
        for m, stop in zip(articles, [a.start() for a in articles[1:]] + [end.start()])
    ):
        return "missing_operative_body_or_closing", evidence
    evidence["article_count"] = len(articles)
    # Folding changes character offsets but preserves the source line boundaries.
    evidence["article_lines"] = [folded.count("\n", 0, match.start()) for match in (*articles, end)]
    return "verified_original_text", evidence


def _run(command):
    return subprocess.run(command, check=True, capture_output=True, timeout=60).stdout.decode("utf-8")


def _classify(row: dict, path: Path) -> dict:
    path = Path(path).resolve()
    raw = path.read_bytes()
    result = {"bucket": "metadata_only", "kind": "unknown", "sha256": sha256(raw).hexdigest(),
              "text": "", "evidence": {}, "reason": "unsupported_original_format"}
    gap = None
    try:
        if raw.startswith(b"%PDF-"):
            result["kind"] = "pdf"
            text = _run(["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"])
            pages = text.rstrip("\n").split("\f")
            if pages and not pages[-1].strip():
                pages.pop()
            if not any(page.strip() for page in pages):
                result["reason"] = "scan_without_reviewed_transcription"
                return result
            if any(not page.strip() for page in pages):
                gap = "untranscribed_pdf_page"
            # A mixed scan may have only a header or page number in its text layer.
            images = _run(["pdfimages", "-list", str(path)])
            if any(re.match(r"\s*\d+\s+\d+\s+", line) for line in images.splitlines()):
                gap = gap or "pdf_images_require_review"
            if not re.match(r"^0 embedded files\s*$", _run(["pdfdetach", "-list", str(path)])):
                gap = "pdf_embedded_attachment"
        elif raw.startswith((b"{\\rtf", bytes.fromhex("d0cf11e0a1b11ae1"))):
            kind = "rtf" if raw.startswith(b"{\\rtf") else "doc"
            result["kind"] = kind
            if kind == "rtf" and re.search(rb"\\(?:pict|object|trowd)\b", raw):
                gap = "embedded_attachment_or_table"
            if kind == "doc":
                # textutil drops table layout and can omit embedded Word objects.
                html = _run(["textutil", "-noload", "-nostore", "-format", kind, "-convert", "html",
                             "-encoding", "UTF-8", "-stdout", str(path)])
                if (re.search(r"<(?:img|object|table|embed|svg)\b", html, re.I)
                        or any(item in raw for item in (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff",
                                                   "Ole10Native".encode("utf-16le")))):
                    gap = "embedded_attachment_or_table"
            text = _run(["textutil", "-noload", "-nostore", "-format", kind, "-convert", "txt",
                         "-encoding", "UTF-8", "-stdout", str(path)])
        else:
            if raw.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"II*\0", b"MM\0*", b"GIF8")):
                result.update(kind="image", reason="scan_without_reviewed_transcription")
            elif raw.lstrip().lower().startswith((b"<!doctype html", b"<html")):
                result.update(kind="html", reason="unexpected_web_page", bucket="failed")
            return result
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        result["reason"] = f"extraction_unavailable:{type(exc).__name__}"
        return result
    text = text.strip()
    reason, evidence = _assess_text(row, text)
    result.update(reason=reason if reason == "mismatched_source_identity" else gap or reason, evidence=evidence)
    if gap:
        evidence["text_assessment"] = reason
        evidence["format_gap"] = gap
    elif reason == "verified_original_text":
        result.update(bucket="full_text", text=text)
    return result


REVIEW_DIR = Path(__file__).with_name("ac_reviewed")
REVIEWS = json.loads((REVIEW_DIR / "reviews.json").read_bytes())


def _reviewed(row, result):
    receipt = REVIEWS.get(result["sha256"])
    if receipt is None or any(row.get(k) != v for k, v in receipt["inventory"].items()):
        return result
    review = receipt["review"]
    status = review.get("identity_status", "verified")
    result["evidence"] = dict(result["evidence"], identity_verified=status == "verified", visual_review=review)
    if status != "verified":
        return dict(result, bucket="metadata_only", reason=status, text="")
    if "text_sha256" in review:
        transcript = (REVIEW_DIR / f"{row['id']}.txt").read_bytes()
        if sha256(transcript).hexdigest() != review["text_sha256"]:
            raise ValueError("reviewed Acre transcription digest mismatch")
        result.update(text=transcript.decode("utf-8"), bucket="full_text", reason="visually_verified_transcription")
    return result


def classify(row: dict, path: Path) -> dict:
    return _reviewed(row, _classify(row, path))


def fallback(row: dict, result: dict) -> dict:
    """Return publisher-supplied publication locators and capture-backed fallback evidence."""
    fields = {"veiculo_publicacao": "vehicle", "data_publicacao": "date",
              "pagina_inicio_publicacao": "first_page", "pagina_fim_publicacao": "last_page"}
    publication = {label: row[key] for key, label in fields.items() if row.get(key) not in (None, "")}
    # A DOI or gazette citation identifies a publication only when actually supplied.
    # A date, act number or source file name never resolves to an edition or page by itself.
    if isinstance(row.get("doi"), str) and re.fullmatch(r"10\.\d{4,9}/\S+", row["doi"]):
        publication["doi"] = row["doi"]
    original = {"status": "no_verified_capture"}
    output = {"publication": publication, "original": original}
    receipt = result.get("receipt", {})
    url = (row.get("texto_integral") or "").replace("http://", "https://", 1)
    if (result.get("status") != "captured" or receipt.get("id") != row["id"]
            or not url.startswith("https://sapl.al.ac.leg.br/media/") or receipt.get("url") != url
            or not re.fullmatch("[0-9a-f]{64}", result.get("sha256", ""))
            or receipt.get("sha256") != result["sha256"]):
        return output
    kind = result.get("kind")
    evidence = result.get("evidence", {})
    assessment = evidence.get("text_assessment", result.get("reason"))
    original.update(kind=kind, sha256=result["sha256"])
    if evidence.get("identity_verified") is True and kind in {"pdf", "doc", "rtf"}:
        original.update(status="identity_verified_facsimile" if kind == "pdf" else "identity_verified_original",
                        url=url)
    elif assessment == "mismatched_source_identity":
        original["status"] = "identity_mismatch"
    elif assessment in {"attachment_or_other_publication", "unverified_legislative_attachment"}:
        original["status"] = "attachment_or_other_publication"
    elif result.get("reason") == "scan_without_reviewed_transcription":
        original["status"] = "unverified_scan"
    else:
        original["status"] = "unverified_original"
    return output
