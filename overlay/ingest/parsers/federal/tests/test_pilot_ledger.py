import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from overlay.ingest.parsers.federal import pilot_ledger as ledger


def test_two_baseline_rows_cannot_claim_one_origin():
    rows = [{"id": "a", "discovery": {"id": "b"}}, {"id": "b"}]
    with pytest.raises(ValueError, match="origin"):
        ledger.check_identities(rows)


def test_rerun_requires_byte_identical_ledger(tmp_path):
    actual, expected = [tmp_path / name for name in ("actual", "expected")]
    for directory in (actual, expected):
        directory.mkdir()
        for name in ledger.REPORT_FILES:
            (directory / name).write_text("a")
    ledger.compare_reports(actual, expected)
    (actual / "ledger.jsonl").write_text("b")
    with pytest.raises(ValueError, match="ledger.jsonl"):
        ledger.compare_reports(actual, expected)


def test_output_cannot_be_inside_input_or_reuse_a_store(tmp_path):
    source = tmp_path / "input"
    source.mkdir()
    for target in (source / "child", tmp_path):
        with pytest.raises(ValueError):
            ledger.validate_output(target, [source])


def test_failed_build_does_not_leave_a_partial_candidate(tmp_path):
    def broken(directory):
        (directory / "federal.jsonl").write_text("partial")
        raise ValueError("broken")
    output = tmp_path / "candidate"
    with pytest.raises(ValueError, match="broken"):
        ledger.publish(output, broken)
    assert list(tmp_path.iterdir()) == []


def test_frozen_ledger_reconciles_original_ids_evidence_and_tiers():
    root = Path(ledger.__file__).resolve().parents[3] / "inventories/federal/pilot"
    raw = (root / "ledger.jsonl").read_bytes()
    summary = json.loads((root / "summary.json").read_bytes())
    assert hashlib.sha256(raw).hexdigest() == summary["sha256"]["ledger.jsonl"]
    rows = [json.loads(s) for s in raw.splitlines()]
    assert len(rows) == len({r["id"] for r in rows}) == len({r["origin_id"] for r in rows}) == 790
    assert len({r["replay"]["senate_id"] for r in rows}) == 790
    assert sum(r["origin_id"] != r["id"] for r in rows) == 6
    assert summary["nationwide_denominator"] is None
    assert summary["pilot_html_used"] == 799 and summary["unassigned_pilot_html"] == []
    editions = [e for r in rows for e in r["editions"]]
    assert Counter(e["role"] for e in editions) == {"original": 760, "compiled": 32, "republication": 9}
    primaries = [e for e in editions if e["primary"]]
    assert len(primaries) == 790
    assert sum(bool(e["annotations"]["commencement_date"]) for e in primaries) == 280
    assert all(e["annotations"]["xml_status_checked"] for e in primaries)
    assert all(e["annotations"]["visible_annotation_markers"] == e["annotations"]["retained_annotation_markers"]
               for e in primaries)
    assert Counter(r["tier"] for r in rows) == {"A": 71, "B": 706, "C": 13}
    for tier, stats in summary["comparisons"]["by_tier"].items():
        cohort = [r for r in rows if r["tier"] == tier]
        assert stats["acts"] == len(cohort)
        assert stats["candidate_availability"] == Counter(r["candidate"]["availability"] for r in cohort)
        assert stats["demotions"] == sum(
            r["baseline"]["availability"] == "full_text" and r["candidate"]["availability"] != "full_text"
            for r in cohort
        )
        assert stats["candidate_articles"] == stats["baseline_articles"] + sum(
            len(r["articles"]["added"]) - len(r["articles"]["removed"]) for r in cohort
        )
    for row in rows:
        selected, = [v for v in row["editions"] if v["primary"]]
        assert selected["sha256"] == row["baseline"]["capture_sha256"] == row["candidate"]["capture_sha256"]
        assert selected["availability"] == row["candidate"]["availability"]
        if selected["availability"] == "full_text":
            assert selected["article_rows"] > 0
            assert row["annex"]["annex_status"] == "complete"
