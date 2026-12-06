"""Check the published run against frame sizes measured directly from publisher pages."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import pytest

RECEIPTS = Path(__file__).resolve().parents[2] / "verification/q1-651"
# Independently counted from distinct publisher IDs in JSON and HTML list captures.
FRAMES = {
    "federal": (2901, 8244, 3931),
    "ac": (2366, 0, 1370),
    "rj": (225, 0, 0),
    "pr": (17724, 0, 0),
}


@pytest.mark.parametrize("source", FRAMES)
def test_published_sample_reconciles_with_measurements(source):
    root = RECEIPTS / source
    report = json.loads((root / "report.json").read_bytes())
    data = (root / "sample.jsonl").read_bytes()
    assert report["sample_sha256"] == sha256(data).hexdigest()
    rows = [json.loads(line) for line in data.splitlines()]
    assert len({r["id"] for r in rows}) == len(rows)
    assert all(r["source"] == source for r in rows)
    statuses = Counter((r["tier"], r["decade"], r["kind"], r["status"]) for r in rows)
    for tier, size in zip("ABC", FRAMES[source], strict=True):
        selected = [r for r in rows if r["tier"] == tier]
        counts = Counter(r["status"] for r in selected)
        summary = report["tiers"][tier]
        assert summary["population"] == size
        assert summary["selected"] == len(selected) == min(400, size)
        assert summary["statuses"] == counts
        assert summary["compared"] == counts["match"] + counts["mismatch"]
        assert summary["with_historical_text"] == sum(bool(r["historical"]) for r in selected)
        assert summary["with_fresh_text"] == sum(bool(r["fresh"]) for r in selected)
        assert summary["mismatch_fraction_of_compared"] is None
        for row in selected:
            if not row["fresh"]:
                assert row["status"] == ("missing_fresh_text" if row["historical"] else "both_missing")
    assert sum(s["population"] for s in report["strata"]) == sum(FRAMES[source])
    assert sum(s["selected"] for s in report["strata"]) == len(rows)
    for s in report["strata"]:
        assert (s["selected"] > 0) == (s["population"] > 0)
        assert s["selected"] == sum(s["statuses"].values())
        for status, n in s["statuses"].items():
            assert statuses[s["tier"], s["decade"], s["kind"], status] == n


def test_reviewed_acre_body_remains_a_fresh_only_observation():
    rows = [json.loads(line) for line in (RECEIPTS / "ac/sample.jsonl").read_bytes().splitlines()]
    law, = [row for row in rows if row["fresh"]]
    assert law["id"] == "urn:jl:ac_estadual:sapl:1513"
    assert law["status"] == "missing_historical_text"
    assert law["fresh"]["body_sha256"] == "b4adc73fe688899c444863e513744578eb82a64bfb39ff773a2d1f662b9bb201"
    assert law["fresh"]["retrieved_at"].startswith("2026-12-06T05:20:53")
