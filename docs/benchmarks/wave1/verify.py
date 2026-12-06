"""Reconcile the committed measurements without a database or input archive."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(path):
    return json.loads((ROOT / path).read_bytes())


def verify():
    combined = read("sp-federal/combined.json")
    rows = combined["inputs"]
    assert set(rows) == {
        "federal",
        "sp_estadual",
        "pr_estadual",
        "rj_estadual",
        "ba_estadual",
        "mg_estadual",
        "rs_estadual",
    }
    assert sum(v["jsonl_bytes"] for v in rows.values()) == 1_046_320_667
    assert (
        sum(v["availability"].get("metadata_only", 0) for v in rows.values()) == 70_395
    )
    assert {s: v["availability"]["full_text"] for s, v in rows.items()} == combined[
        "indexed_full_rows"
    ]
    assert (
        sum(combined["indexed_full_rows"].values())
        == combined["fts_docsize_rows"]
        == 129_484
    )
    first = read("sp-federal/measurement.json")["phases"]
    repeat = read("sp-federal/repeat.json")["phases"]
    for original, rerun in zip(first, repeat, strict=True):
        for field in (
            "inputs",
            "snapshot",
            "sqlite_file_bytes",
            "object_bytes",
            "indexed_full_rows",
        ):
            assert original[field] == rerun[field], field
    for older, newer in (first, repeat):
        assert newer["delta_from_previous"] == {
            "federal": {"added": 0, "removed": 0, "changed_serialized_rows": 4},
            "sp_estadual": {"added": 0, "removed": 0, "changed_serialized_rows": 26},
        }
        for source in newer["inputs"]:
            assert newer["inputs"][source]["sha256"] == rows[source]["sha256"]
        assert newer["fts_docsize_rows"] - older["fts_docsize_rows"] == 26
        for phase in (older, newer, combined):
            parts = phase["object_bytes"]
            # dbstat reports object pages. The file can also contain unassigned pages.
            assert 0 < sum(parts.values()) <= phase["sqlite_file_bytes"]
            assert (
                sum(v for k, v in parts.items() if k.startswith("terms_"))
                == phase["fts_bytes"]
            )

    pr_rj = read("pr-rj/measured.json")["phases"]
    pr = pr_rj["pr_estadual.import"]
    assert (
        pr["full_text"] + pr["metadata_only"] + len(pr["failed_records"])
        == pr["inventory_count"]
        == 17_724
    )
    assert rows["pr_estadual"]["sha256"] == pr["corpus_sha256"]
    assert pr["failed_records"][0]["id"] == "258039"
    senate = read("sp-federal/senate.json")
    assert senate["pilot_sha256"] == rows["federal"]["sha256"]
    assert (
        sum(v["full_text"] + v["metadata_only"] for v in senate["buckets"].values())
        == 15_076
    )
    backfill = read("pr-rj/rj-backfill.json")["phases"]
    assert any(
        v.get("corpus_sha256") == rows["rj_estadual"]["sha256"]
        and v["store_count"] == 3
        for v in backfill.values()
    )
    assert sum(pr_rj["register.import"]["identified_rows_by_sheet"].values()) == 11_041
    for uf, v in read("samples/result.json")["phases"]["initial"]["sources"].items():
        assert rows[uf.lower() + "_estadual"]["sha256"] == v["jsonl_sha256"]

    trials = read("native/results.json")["trials"]
    assert len(trials) == 2
    for trial in trials:
        assert [phase["applied"] for phase in trial] == [69, 16, 0]
        for phase, expected in zip(trial, (69, 85, 85), strict=True):
            after = phase["after"]
            assert after["relations"]["legal_text"]["rows"] == expected
            assert after["relations"]["jl_native_applied"]["rows"] == expected
            assert (
                after["indexes"]["legal_article_bm25"]
                and after["indexes"]["legal_text_bm25"]
            )
            assert (
                phase["client_maxrss_bytes"] > 0 and after["db_cgroup_peak_bytes"] > 0
            )
        assert (
            trial[1]["after"]["relations"]["legal_article"]["rows"]
            == trial[2]["after"]["relations"]["legal_article"]["rows"]
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable evidence checks")
    verify()
    print(
        "Verified source hashes, coverage, historical deltas, native counts and search allocation."
    )
