"""Independent check of the archived publisher totals and the CDC identity join."""

from collections import Counter
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from overlay.ingest.parsers.federal.senate_inventory import BASE, detail, listing, with_annual_sample

DATA = Path(__file__).parents[4] / "inventories/federal/senate"
EXPECTED = {1891: 963, 1920: 880, 1946: 3497, 1970: 2355, 1990: 1707, 2005: 2172,
            2015: 1028, 2020: 1184, 2025: 1290}


def test_archived_annual_lists_and_detail_join():
    assert (DATA / "annual-lists.zip").is_file(), "nine publisher responses missing"
    report = json.loads((DATA / "summary.json").read_bytes())
    all_ids = set()
    with ZipFile(DATA / "annual-lists.zip") as archive:
        assert set(archive.namelist()) == {f"{year}.json" for year in EXPECTED}
        for year, count in EXPECTED.items():
            data = archive.read(f"{year}.json")
            rows = json.loads(data)["ListaDocumento"]["documentos"]["documento"]
            source = {row["id"]: row for row in rows}
            info = report["years"][str(year)]
            assert hashlib.sha256(data).hexdigest() == info["sha256"]
            assert len(rows) == info["raw_rows"]
            assert len(source) == count == info["count"]
            assert info["by_type"] == Counter(row["tipo"] for row in source.values())
            records, duplicates = listing(data, year)
            assert info["by_tier"] == Counter(row["tier"] for row in records.values())
            assert dict(duplicates) == info["duplicate_rows_by_id"]
            assert not all_ids.intersection(source)
            all_ids.update(source)
            if year == 1990:
                fixture = Path(__file__).parents[4] / "fixtures/raw/federal/sample.json"
                cdc = detail(json.loads(fixture.read_bytes())["senado_xml"].encode(), records["549954"])
                assert len(cdc["publications"]) == 3
                assert len(cdc["vides"]) == 117
    assert report["distinct_acts"] == len(all_ids)
    assert report["raw_rows"] == len(all_ids) + 47


def test_sample_can_seed_historical_inventory_collection():
    read = with_annual_sample(None)
    rows, _ = listing(read(f"{BASE}/lista?ano=1990"), 1990)
    assert rows["549954"]["number"] == "8078"
