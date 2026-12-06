"""Verified page references for the 2023 Amazonas court-fee publication."""
import json
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[4]
PDF = Path("overlay/fixtures/raw/sapl/am/12944.pdf")
URL = "https://sapl.al.am.leg.br/media/sapl/public/normajuridica/2023/12944/6646.pdf"
DIGEST = "f6dbd9809c70add57fa36156f4e9395c36eea08b3960974649405606b4e9702f"
FETCHED = "2026-12-06T08:22:55.714195+00:00"


def _provisions(filename, digest):
    data = (ROOT / "overlay/inventories/sapl/am" / filename).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"unexpected Amazonas transcription: {filename}")
    return [dict(article, history="unavailable") for article in json.loads(data)]


def apply_fee_facsimile(doc):
    row = doc["publisher_record"]
    if (row.get("id"), row.get("tipo"), row.get("numero"), row.get("ano"), row.get("data")) != (
            12944, 1, "6646", 2023, "2023-12-15"):
        return
    if row.get("texto_integral") not in (URL, URL.replace("https:", "http:", 1)):
        return
    if sha256((ROOT / PDF).read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Amazonas fee schedule differs from the reviewed facsimile")
    schedules = (ROOT / "overlay/inventories/sapl/am/6646-schedules.json").read_bytes()
    if sha256(schedules).hexdigest() != "ac1f5979581f90283cd41d47a4f4285fa2c2b6cfe47515bf0f3dd8ddc2fe1629":
        raise ValueError("unexpected Amazonas fee schedule transcription")
    articles = _provisions("6646-provisions.json", "c378126206ff81587fc55c17e113150fdaa05eae6ebb9d02229b2e580e29a9ba")
    doc.pop("metadata_only_reason", None)
    doc.update(
        availability="full_text", articles=articles, text="\n".join(article["text"] for article in articles),
        date_source="original_text", source_url=URL, fetched_at=FETCHED, commencement_date="2024-01-01",
        commencement_evidence={"article": "44", "page": 9, "source_url": URL + "#page=9",
                               "text": "Art. 44. Esta Lei entra em vigor no dia 1º de janeiro de 2024."},
        capture=dict(sha256=DIGEST, media_type="application/pdf", role="original_text", retrieved_at=FETCHED),
        facsimile=dict(capture_path=str(PDF), source_url=URL, pages=15, schedule_pages=json.loads(schedules),
                       tables=[dict(label=label, first_page=start, last_page=end,
                                    source_url=f"{URL}#page={start}")
                               for label, start, end in (("I", 10, 11), ("II", 11, 11), ("III", 11, 12),
                                                         ("IV", 12, 13), ("V", 13, 15))]),
    )


def apply_tax_code_facsimile(doc):
    """Retain the original tax schedules and distinguish effects from commencement."""
    row = doc["publisher_record"]
    if (row.get("id"), row.get("tipo"), row.get("numero"), row.get("ano"), row.get("data")) != (
            828, 2, "37", 2004, "2004-09-28"):
        return
    url = "https://sapl.al.am.leg.br/media/sapl/public/normajuridica/2004/828/828_texto_integral.pdf"
    if row.get("texto_integral") not in (url, url.replace("https:", "http:", 1)):
        return
    pdf = Path("overlay/fixtures/raw/sapl/am/828.pdf")
    digest = "81b44705dacb1e7b9ffb64431ddeea111922c844f7870e9940312989d6493b4c"
    if sha256((ROOT / pdf).read_bytes()).hexdigest() != digest:
        raise ValueError("Amazonas tax code amendment differs from the reviewed publication")
    fetched = "2026-12-06T08:13:55.833036+00:00"
    articles = _provisions("37-2004-provisions.json", "3852a3595fcc45fda862d7d65e4d3f324594bd7c975e29ef10b8c7bfe0b347c2")
    doc.pop("metadata_only_reason", None)
    doc.update(
        availability="full_text", articles=articles, text="\n".join(article["text"] for article in articles),
        date_source="original_text", source_url=url, fetched_at=fetched,
        capture=dict(sha256=digest, media_type="application/pdf", role="original_text", retrieved_at=fetched),
        facsimile=dict(capture_path=str(pdf), source_url=url, pages=13),
        commencement_evidence=dict(article="2", page=13, source_url=url + "#page=13",
            text="Respeitado o disposto no artigo 150, inciso III, alínea “c” da Constituição Federal, "
                 "esta Lei Complementar entra em vigor na data de sua publicação, operando seus efeitos "
                 "a partir de 1.º de janeiro de 2005."),
        effects_from="2005-01-01",
    )
