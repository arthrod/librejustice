import pytest

from overlay.ci.q1_publishers import measure


def test_draw_represents_each_stratum_and_retains_empty_tiers():
    rows = [(f"source:{i}", "A", 2000, "law") for i in range(490)]
    rows += [("source:rare", "A", 2010, "decree"), ("source:tiny", "B", 2010, "law")]
    report, drawn = measure("source", rows, {}, "fixed")
    assert (report, drawn) == measure("source", list(reversed(rows)), {}, "fixed")
    assert [r["selected"] for r in report["tiers"].values()] == [400, 1, 0]
    assert "source:rare" in {row["id"] for row in drawn}
    assert report["tiers"]["A"]["compared"] == 0
    assert report["tiers"]["A"]["mismatch_fraction_of_compared"] is None
    assert all(row["status"] == "both_missing" for row in drawn)
    assert any(s["population"] == 0 for s in report["strata"])
    assert any(s["population"] == s["selected"] == 1 for s in report["strata"])
    assert measure("source", rows, {}, "another")[1] != drawn


def test_duplicate_across_strata_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        measure("source", [("s:1", "A", 2000, "law"), ("s:1", "B", 2000, "law")], {}, "x")
