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


def test_verified_pair_outcomes_and_rejected_observations_keep_same_draw(monkeypatch, tmp_path):
    from overlay.ci import q1_observation
    from overlay.ci.q1_audit import digest
    rows = [(f"pr_estadual:{n}", "A", 1990, "lei") for n in range(4)]
    doc = dict(date="1995-01-01", fetched_at="2001-01-01T00:00:00Z", source_url="fixture",
               capture={"sha256": "a" * 64, "role": "original_text"}, availability="full_text",
               text="Art. 1º")
    baseline = {r[0]: doc for r in rows}
    baseline[rows[3][0]] = dict(doc, text="", availability="metadata_only")

    def verify(source, key, *args):
        if key.endswith(":2"):
            raise ValueError("different act")
        return {"normalized_sha256": digest(("Art. 2º" if key.endswith(":1") else "Art. 1º").encode())}

    monkeypatch.setattr(q1_observation, "verify", verify)
    report, results = measure("pr", rows, baseline, "same", archive=tmp_path)
    assert report["draw_sha256"] == measure("pr", rows, {}, "same")[0]["draw_sha256"]
    by_id = {r["id"]: r for r in results}
    assert [by_id[r[0]]["status"] for r in rows] == [
        "match", "mismatch", "missing_fresh_text", "missing_historical_text"]
    assert by_id["pr_estadual:2"]["rejection"] == "different act"
    assert report["tiers"]["A"]["mismatch_fraction_of_compared"] == 0.5
