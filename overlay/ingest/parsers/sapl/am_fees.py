"""Verified page references for the 2023 Amazonas court-fee publication."""
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[4]
PDF = Path("overlay/fixtures/raw/sapl/am/12944.pdf")
URL = "https://sapl.al.am.leg.br/media/sapl/public/normajuridica/2023/12944/6646.pdf"
DIGEST = "f6dbd9809c70add57fa36156f4e9395c36eea08b3960974649405606b4e9702f"
FETCHED = "2026-12-06T08:22:55.714195+00:00"


def apply_fee_facsimile(doc):
    row = doc["publisher_record"]
    if (row.get("id"), row.get("tipo"), row.get("numero"), row.get("ano"), row.get("data")) != (
            12944, 1, "6646", 2023, "2023-12-15"):
        return
    if row.get("texto_integral") not in (URL, URL.replace("https:", "http:", 1)):
        return
    if sha256((ROOT / PDF).read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Amazonas fee schedule differs from the reviewed facsimile")
    doc.update(
        source_url=URL, fetched_at=FETCHED, commencement_date="2024-01-01",
        commencement_evidence={"article": "44", "page": 9, "source_url": URL + "#page=9",
                               "text": "Art. 44. Esta Lei entra em vigor no dia 1º de janeiro de 2024."},
        capture=dict(sha256=DIGEST, media_type="application/pdf", role="original_text", retrieved_at=FETCHED),
        metadata_only_reason="Fee table values have not been verified against every row and column.",
        facsimile=dict(capture_path=str(PDF), source_url=URL, pages=15,
                       tables=[dict(label=label, first_page=start, last_page=end,
                                    source_url=f"{URL}#page={start}")
                               for label, start, end in (("I", 10, 11), ("II", 11, 11), ("III", 11, 12),
                                                         ("IV", 12, 13), ("V", 13, 15))]),
    )
