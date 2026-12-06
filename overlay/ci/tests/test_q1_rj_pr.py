import json
from pathlib import Path
import shutil

import pytest

from overlay.ci import q1_pr, q1_rj

OVERLAY = Path(__file__).resolve().parents[2]
RJ = OVERLAY / "inventories/rj_estadual/ordinary-index"
PR = OVERLAY / "fixtures/raw/pr_estadual"


def test_rj_reconciles_publisher_pagination_and_keeps_undated_entry():
    scope, rows = q1_rj.load(RJ)
    assert scope["next_start"] == 225 and scope["complete"] is False
    assert scope["overlapping_rows"] == 15
    assert len({r[0] for r in rows}) == len(rows) == 225
    assert all(r[0].startswith("rj_estadual:") and r[1] == "A" and r[3] == "lei" for r in rows)
    assert [r[2] for r in rows].count(0) == 1


def test_rj_rejects_exaggerated_scope(tmp_path):
    shutil.copytree(RJ, tmp_path, dirs_exist_ok=True)
    summary = tmp_path / "summary.json"
    summary.write_text(json.dumps(dict(json.loads(summary.read_bytes()), complete=True)))
    with pytest.raises(ValueError, match="complete"):
        q1_rj.load(tmp_path)


def test_pr_checks_all_annual_pages_and_keeps_conflicting_id():
    scope, rows = q1_pr.load(PR)
    assert scope["absent_years_between_captures"] == [2020]
    assert len(scope["counts_by_listing_year"]) == 58
    assert sum(scope["counts_by_listing_year"].values()) == 17725
    assert len({r[0] for r in rows}) == len(rows) == 17724
    assert scope["conflicting_ids"] == ["258039"]
    assert ("pr_estadual:258039", "A", 0, "lei") in rows


def test_pr_checks_ledger_hash_before_sampling(tmp_path):
    ledger, = PR.glob("annual_ordinary_*.json")
    (tmp_path / ledger.name).write_bytes(ledger.read_bytes().replace(b'"count": 17725', b'"count": 18000'))
    with pytest.raises(ValueError, match="ledger digest"):
        q1_pr.load(tmp_path)


def test_new_pr_freeze_accepts_independently_pinned_ledger_and_checks_origin(tmp_path):
    from hashlib import sha256
    from os import link
    ledger, = PR.glob("annual_ordinary_*.json")
    archive, = PR.glob("annual_ordinary_*.tar.gz")
    link(archive, tmp_path / archive.name)
    data = json.loads(ledger.read_bytes())
    data["scope"] += " Independent replay."
    raw = json.dumps(data).encode()
    (tmp_path / ledger.name).write_bytes(raw)
    assert len(q1_pr.load(tmp_path, ledger_sha256=sha256(raw).hexdigest())[1]) == 17724
    data["years"]["1968"]["url"] = "https://example.org"
    raw = json.dumps(data).encode()
    (tmp_path / ledger.name).write_bytes(raw)
    with pytest.raises(ValueError, match="publisher"):
        q1_pr.load(tmp_path, ledger_sha256=sha256(raw).hexdigest())
