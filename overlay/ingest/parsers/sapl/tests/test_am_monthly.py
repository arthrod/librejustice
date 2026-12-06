import json
from pathlib import Path

import pytest

from overlay.ingest.parsers.sapl.am_monthly import matches
from overlay.ingest.parsers.sapl.replay import replay_inventory


def test_exact_monthly_candidates_retain_both_official_sources():
    archive = Path(__file__).resolve().parents[4] / "inventories/sapl/am"
    _, inventory = replay_inventory("am", archive)
    page = archive / "legisla/month-1692.html"
    receipt = json.loads(page.with_suffix(".json").read_bytes())
    results = matches(page.read_bytes(), receipt, inventory)
    law, = [r for r in results if r["sapl_id"] == 1692]
    assert (law["number"], law["date"]) == ("4", "1959-01-28")
    assert law["edition_url"].endswith("/1959/1/12179")
    assert law["listing_sha256"] == receipt["sha256"]
    assert law["sapl_page_sha256"] == next(e.page_sha256 for e in inventory if e.row["id"] == 1692)
    with pytest.raises(ValueError, match="digest mismatch"):
        matches(page.read_bytes() + b" ", receipt, inventory)


def test_december_1954_listing_omits_the_comma_before_the_date():
    archive = Path(__file__).resolve().parents[4] / "inventories/sapl/am"
    _, inventory = replay_inventory("am", archive)
    page = archive / "legisla/month-3568.html"
    law, = matches(page.read_bytes(), json.loads(page.with_suffix(".json").read_bytes()), inventory)
    assert (law["sapl_id"], law["number"], law["date"]) == (3455, "156", "1954-12-15")
