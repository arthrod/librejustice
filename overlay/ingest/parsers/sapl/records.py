"""Normalize publisher inventory rows and replay reviewed official facsimiles."""
from datetime import date
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

from overlay.ingest.parsers.commencement import publication_clause
from overlay.ingest.parsers.statutory_articles import start_article
from overlay.verification.ro_publication import verified_publication

from .am_fees import apply_fee_facsimile, apply_tax_code_facsimile
from .am_legisla import apply_reviewed_edition
from .inventory import integer, origin, page_url


ROOT = Path(__file__).resolve().parents[4]
ACRE_PDF = ROOT / "overlay/fixtures/raw/sapl/ac/sample.pdf"
ACRE_TRANSCRIPT = Path(__file__).with_name("ac-2508.txt")
ACRE_PDF_SHA256 = "875e4c66b330162c191721daa4d63ab89cf6338108fce030398290583a90e25d"
ACRE_TEXT_SHA256 = "5cebb54022768a06a655767f4c5a0185a8beb4d3d97081f0633ae7982fd1cd2e"


@lru_cache(maxsize=1)
def amazonas_transcriptions():
    return json.loads((ROOT / "overlay/fixtures/raw/sapl/am/transcriptions.json").read_bytes())


def is_bill(row):
    return bool(re.match(r"(?:projeto\b|proposta de emenda\b|(?:pl|plp|pec)\b)",
                         row["__str__"].lstrip(), re.I))


def _iso(value):
    if value is None or value == "":
        return None
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("invalid SAPL publisher date")
    return date.fromisoformat(value).isoformat()


def _acre_body(row, record_url):
    survey = json.loads((ROOT / "overlay/manifests/state-sources.json").read_bytes())
    sample = next(entry["sample"] for entry in survey if entry["uf"] == "AC")
    if (row["id"] != sample["id"] or row["ano"] != 2006 or row["numero"] != "55"
            or row["tipo"] != 7 or row["__str__"].strip() != sample["title"]
            or record_url != sample["record_url"] or row["texto_integral"] != sample["original_text_url"]
            or row.get("data") not in (None, "", "2006-04-20")
            or sample["url"] != sample["original_text_url"].replace("http://", "https://", 1)):
        return None
    pdf = ACRE_PDF.read_bytes()
    transcript = ACRE_TRANSCRIPT.read_bytes()
    if (sample["sha256"] != ACRE_PDF_SHA256 or sha256(pdf).hexdigest() != ACRE_PDF_SHA256
            or sha256(transcript).hexdigest() != ACRE_TEXT_SHA256):
        raise ValueError("Acre sample PDF or reviewed transcription digest mismatch")
    return sample, transcript.decode("utf-8").strip()


def _ro_body(doc, proof):
    gazette = proof["sources"]["gazette"]
    page = proof["gazette_page"]
    fetched = proof["fetched_at"]
    articles = [
        start_article(str(article["number"]), f"Art. {article['number']}° {article['text']}", [])
        for article in proof["articles"]
    ]
    del doc["metadata_only_reason"]
    doc.update(
        text=proof["act_text"], articles=articles, availability="full_text",
        date=proof["law_date"], date_source="original_text",
        publication_date=proof["publication_date"], publication_source=f"{gazette['url']}#page={page}",
        source_url=gazette["url"], fetched_at=fetched,
        capture={"sha256": gazette["sha256"], "media_type": "application/pdf",
                 "role": "original_text", "retrieved_at": fetched},
        facsimile={"capture_path": gazette["path"], "page": page, "gazette_issue": proof["gazette_issue"],
                   "protocol": proof["protocol"], "sapl_page": proof["sources"]["sapl_page"]},
        **publication_clause(articles, proof["publication_date"]),
    )


def _apply_reviewed_acre_budget(doc, row):
    reviewed = Path(__file__).with_name("ac_reviewed")
    originals = ROOT / "overlay/verification/q1-651/observations/ac"
    uid = row["id"]
    if uid == 1196:
        originals = ROOT / "overlay/verification/ac-645/originals"
    receipt = json.loads((originals / f"{uid}.json").read_bytes())["receipt"]
    digest = receipt["sha256"]
    entry = json.loads((reviewed / "reviews.json").read_bytes())[digest]
    if any(row.get(key) != value for key, value in entry["inventory"].items()):
        return
    review = entry["review"]
    transcript = (reviewed / f"{uid}.txt").read_bytes()
    if (sha256(transcript).hexdigest() != review["text_sha256"]
            or sha256((originals / digest).read_bytes()).hexdigest() != digest
            or receipt["url"] != row["texto_integral"].replace("http://", "https://", 1)):
        raise ValueError("Acre budget law source or transcription differs from the reviewed evidence")
    text = transcript.decode("utf-8")
    provisions = re.split(r"(?m)^\s*Rio Branco, ", text, maxsplit=1)[0]
    parts = re.split(r"(?m)^[ \t]*(?=Art\. [123]º)", provisions)
    if len(parts) != 4:
        raise ValueError("Acre budget law provision boundaries differ from the review")
    articles = [start_article(str(i), part.strip(), []) for i, part in enumerate(parts[1:], 1)]
    labels = ("I", "II") if uid == 1196 else ("ÚNICO",)
    annexes = re.split(r"(?m)^[\f \t]*(?=ANEXO (?:I{1,2}|ÚNICO)[ \t]*$)", text)[1:]
    for label, body in zip(labels, annexes, strict=True):
        if body.splitlines()[0].strip() != f"ANEXO {label}":
            raise ValueError("Acre budget annex differs from its reviewed heading")
        key = "unico" if label == "ÚNICO" else label
        articles.append(start_article(f"anexo-{key}", body.strip(), []))
    doc.pop("metadata_only_reason")
    doc.update(text=text, articles=articles, availability="full_text", date_source="original_text",
               source_url=receipt["url"], fetched_at=receipt["fetched_at"],
               capture={"sha256": digest, "media_type": receipt["content_type"],
                        "role": "original_text", "retrieved_at": receipt["fetched_at"]},
               facsimile={"capture_path": str((originals / digest).relative_to(ROOT)),
                          "transcription_sha256": review["text_sha256"], "pages": 3})


def survey_document(manifest, raw_input=None):
    from overlay.ingest.parsers.regional_facsimile.parser import parse_inventory

    fixture = {"al_estadual": "al_e1/lei_8971_2023.pdf",
               "am_estadual": "am_estadual_e1/lei_8637_2026.pdf"}[manifest["source_id"]]
    survey = dict(manifest, url=f"fixture://overlay/fixtures/raw/{fixture}")
    path = ROOT / survey["url"].removeprefix("fixture://")
    return parse_inventory(raw_input or path, survey).documents[0]


def original_link_status(row):
    if "texto_integral" not in row:
        return "field_absent"
    link = row["texto_integral"]
    if link is None or isinstance(link, str) and not link.strip():
        return "no_link"
    return "link_supplied" if isinstance(link, str) else "invalid_value"


def normalize_record(uf, row, page, page_sha256, manifest, *, include_acquisition=True):
    if (uf not in ("ac", "al", "am", "ro") or manifest["source_id"] != f"{uf}_estadual"
            or manifest["jurisdiction"] != f"br.{uf}.estadual"):
        raise ValueError("SAPL record and manifest jurisdiction differ")
    identity, year = integer(row["id"]), integer(row["ano"])
    integer(page)
    if row["link_detail_backend"] != f"/norma/{identity}" or not re.fullmatch(r"[0-9a-f]{64}", page_sha256):
        raise ValueError("SAPL row lacks verified record or page identity")
    title = row["__str__"].strip()
    if not title or is_bill(row):
        raise ValueError("missing or ineligible SAPL act title")
    type_label = re.split(r"\s+n[º°]\s*|,\s+de\b", title, maxsplit=1, flags=re.I)[0]
    ascii_label = unicodedata.normalize("NFKD", type_label).encode("ascii", "ignore").decode()
    record_url = origin(uf) + row["link_detail_backend"]
    number = row.get("numero")
    if type(number) not in (int, str) or not str(number).strip():
        raise ValueError("missing SAPL publisher number")
    act_date = _iso(row.get("data"))
    doc = {
        "id": f"urn:jl:{uf}_estadual:sapl:{identity}",
        "source_id": manifest["source_id"], "jurisdiction": manifest["jurisdiction"],
        "doc_type": re.sub(r"[^a-z0-9]+", "_", ascii_label.lower()).strip("_"),
        "number": str(number), "year": year, "date": act_date,
        "date_source": "publisher_record" if act_date else "unavailable",
        "title": title, "text": "", "articles": [], "availability": "metadata_only",
        "metadata_only_reason": {
            "no_link": "The publisher catalogue lists no original text link.",
            "field_absent": "The publisher record omits the original text field.",
            "invalid_value": "The publisher original text field is not a link.",
            "link_supplied": "The linked original has no verified text in this import.",
        }[original_link_status(row)],
        "consolidated": False, "status": "unknown", "licence": manifest["licence_note"],
        "source_url": record_url, "record_url": record_url, "fetched_at": "unrecorded",
        "schema_version": manifest["schema_version"], "publisher_record": row,
        "inventory_page": {"number": page, "url": page_url(uf, page), "sha256": page_sha256},
        "capture": {"sha256": page_sha256, "media_type": "application/json", "role": "inventory",
                    "retrieved_at": "unrecorded"},
    }
    if published := _iso(row.get("data_publicacao")):
        doc["publication_date"] = published
    if (uf, identity) in {("al", 2651), ("am", 15281)}:
        original = survey_document(manifest)
        if (str(number) != original["number"] or act_date != original["date"]
                or row["texto_integral"].replace("http://", "https://", 1) != original["source_url"]):
            raise ValueError(f"{uf.upper()} inventory conflicts with the verified law")
        doc.update(original)
        doc.pop("metadata_only_reason", None)
    if uf == "am" and include_acquisition and (entry := amazonas_transcriptions().get(str(identity))):
        root = ROOT / "overlay/fixtures/raw/sapl/am"
        pdf = root / f"{identity}.pdf"
        url = entry["url"]
        publisher_url = row.get("texto_integral")
        matches_act = (str(number), act_date, year, row.get("tipo")) == (
            entry["number"], entry["date"], int(entry["date"][:4]), 1)
        if matches_act and publisher_url in (url, url.replace("https:", "http:", 1)):
            digest = sha256(pdf.read_bytes()).hexdigest()
            if digest != entry["sha256"]:
                raise ValueError("Amazonas facsimile digest mismatch")
            lines = entry["articles"]
            text = "\n".join(lines)
            fetched = entry["retrieved_at"]
            doc.pop("metadata_only_reason")
            doc.update(availability="full_text", text=text, date_source="original_text", source_url=url,
                       fetched_at=fetched, articles=[start_article(str(i), line, []) for i, line in enumerate(lines, 1)],
                       capture=dict(sha256=digest, media_type="application/pdf", role="original_text", retrieved_at=fetched),
                       facsimile=dict(capture_path=str(pdf.relative_to(ROOT)), page=1, method="reviewed_transcription",
                                      transcription_sha256=sha256(text.encode()).hexdigest()))
    if uf == "am" and include_acquisition:
        apply_reviewed_edition(doc)
        if identity == 12944:
            apply_fee_facsimile(doc)
        elif identity == 828:
            apply_tax_code_facsimile(doc)
    if uf == "ac" and identity in (1196, 1513) and include_acquisition:
        _apply_reviewed_acre_budget(doc, row)
    if uf == "ac" and identity == 2508:
        verified = _acre_body(row, record_url)
        if verified is None:
            doc["metadata_only_reason"] = "The current publisher row differs from the frozen original text receipt."
            return doc
        sample, text = verified
        del doc["metadata_only_reason"]
        doc.update(text=text, availability="full_text", date="2006-04-20", date_source="original_text",
                   source_url=sample["url"], capture={"sha256": sample["sha256"], "media_type": "application/pdf",
                                                      "role": "original_text", "retrieved_at": "unrecorded"},
                   facsimile={"capture_path": sample["path"], "page": 1, "method": "reviewed_transcription",
                              "transcription_sha256": ACRE_TEXT_SHA256})
    if uf == "ro" and (proof := verified_publication(row)):
        _ro_body(doc, proof)
    return doc
