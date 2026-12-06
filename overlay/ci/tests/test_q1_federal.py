"""The federal Q1 frame must reconcile with the archived publisher lists."""
from collections import Counter
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from overlay.ci.q1_federal import load

DATA = Path(__file__).resolve().parents[2] / "inventories/federal/senate"


def test_reconciles_real_annual_lists():
    scope, rows = load(DATA)
    assert len(rows) == len({row[0] for row in rows}) == 15076
    assert scope["raw_rows"] == 15123
    assert sorted(scope["years"]) == "1891 1920 1946 1970 1990 2005 2015 2020 2025".split()
    assert Counter(row[1] for row in rows) == {"A": 2901, "B": 8244, "C": 3931}
    assert ("federal_senate:549954", "A", 1990, "LEI-n") in rows


@pytest.mark.parametrize("tamper", ["sha256", "count", "url", "duplicate_rows_by_id", "raw_rows"])
def test_refuses_stale_or_misbound_receipt(tmp_path, tamper):
    (tmp_path / "annual-lists.zip").symlink_to(DATA / "annual-lists.zip")
    summary = json.loads((DATA / "summary.json").read_bytes())
    summary["years"]["1891"][tamper] = "invalid"
    (tmp_path / "summary.json").write_text(json.dumps(summary))
    with pytest.raises(ValueError, match="1891"):
        load(tmp_path)


def test_refuses_missing_members(tmp_path):
    (tmp_path / "summary.json").symlink_to(DATA / "summary.json")
    with ZipFile(tmp_path / "annual-lists.zip", "w"):
        pass
    with pytest.raises(ValueError, match="members"):
        load(tmp_path)
