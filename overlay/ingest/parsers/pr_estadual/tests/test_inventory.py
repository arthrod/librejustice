import gzip
from pathlib import Path

import pytest

from overlay.ingest.parsers.pr_estadual.inventory import annual_records

RAW = Path(__file__).resolve().parents[4] / "fixtures/raw/pr_estadual/leis_2024.html.gz"


def test_annual_list_retains_the_publisher_id_and_publication_date():
    records = annual_records(gzip.decompress(RAW.read_bytes()))
    assert len(records) == 415
    assert records["331114"]["title"] == "Lei 22.058 - 18 de Julho de 2024"
    assert records["331114"]["publication_date"] == "18/07/2024"
    assert "Defesa Civil" in records["331114"]["summary"]


def test_declared_total_catches_a_truncated_result_table():
    data = gzip.decompress(RAW.read_bytes())
    with pytest.raises(ValueError):
        annual_records(data[:data.index(b"348271_epigrafeAto")])


def test_differences_cover_removals_additions_and_changed_publisher_fields():
    from overlay.ingest.parsers.pr_estadual.inventory import differences

    old = {"11": {"title": "Lei A"}, "12": {"title": "Lei B"}}
    new = {"12": {"title": "Lei B (republicada)"}, "13": {"title": "Lei C"}}
    assert differences(old, new) == {
        "added": ["13"], "removed": ["11"], "changed": {"12": ["title"]},
    }
