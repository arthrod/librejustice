import gzip
from pathlib import Path

from overlay.ingest.parsers.rj_estadual.inventory import parse_page

RAW = Path(__file__).resolve().parents[4] / "fixtures/raw/rj_estadual/ordinary_laws_page_1.html.gz"


def test_official_listing_retains_the_anomalous_record_and_paging_boundary():
    records, next_page = parse_page(gzip.decompress(RAW.read_bytes()), start=1)
    assert len(records) == 15
    assert records["99c5dfbca0b119d383257e68007a0959"]["year"] is None
    assert sum(record["year"] == 1975 for record in records.values()) == 14
    assert next_page == "/CONTLEI.NSF/LeiOrdInt?OpenForm&Start=15&Count=15&ResortAscending=0"


def test_a_truncated_page_cannot_advance_a_checkpoint():
    import pytest

    data = gzip.decompress(RAW.read_bytes()).split(b"</body>")[0]
    with pytest.raises(ValueError):
        parse_page(data, 1)
