from pathlib import Path

from overlay.ingest.parsers.sapl.inventory import inspect


def test_complete_acre_inventory_reconciles_publisher_ids_and_tiers():
    root = Path(__file__).resolve().parents[4] / "inventories/sapl/ac"
    report, rows = inspect("ac", root)
    assert report["errors"] == []
    assert report["status"] == "complete"
    assert report["total_pages"] == 38
    assert len(rows) == report["total_entries"] == 3736
    assert report["by_tier"] == {"A": 2366, "B": 0, "C": 1370}
