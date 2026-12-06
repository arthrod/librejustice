import pytest

from overlay.eval.real_reader import classify


@pytest.mark.parametrize(
    "coverage,expected,hits,error,want",
    [
        (False, None, [], None, "missing_unit"),
        (False, None, [], "HTTP 500", "missing_unit"),
        (True, "lei", [], "HTTP 500", "reader_error"),
        (True, "lei", [("BR", "other"), ("BR", "lei")], None, "hit"),
        (True, "lei", [("FR", "lei")], None, "miss"),
        (True, None, [], None, "correct_empty"),
        (True, None, [("BR", "other")], None, "false_positive"),
    ],
)
def test_distinguish_coverage_and_reader(coverage, expected, hits, error, want):
    assert classify(coverage, expected, hits, error) == want


def test_controls_match_frozen_senate_inventory_and_all_units_are_reported():
    import json
    from zipfile import ZipFile

    from overlay.eval.real_reader import ROOT, cases

    rows = list(cases())
    states = json.loads((ROOT / "manifests/state-sources.json").read_text())
    assert {state["uf"] for state in states} <= {row[0] for row in rows}
    with ZipFile(ROOT / "inventories/federal/senate/annual-lists.zip") as archive:
        records = json.loads(archive.read("2025.json"))["ListaDocumento"]["documentos"][
            "documento"
        ]
    official = {r["norma"] for r in records}
    controls = [row for row in rows if row[3] == "absent"]
    assert len(controls) == 2
    for _, _, tier, _, _, uid in controls:
        date, number = uid.rsplit(":", 1)[1].split(";")
        prefix = {"A": "LEI", "B": "DEC"}[tier]
        assert f"{prefix}-{number}-{date}" in official


def test_missing_units_report_reader_behavior_separately(monkeypatch):
    from collections import Counter

    from overlay.eval import real_reader as reader

    monkeypatch.setattr(reader, "SNAPSHOT_MD5", "e8f647c2bb16c5d329f3eeb735e6f34d")
    monkeypatch.setattr(
        reader, "catalogue", lambda: ({"uid": "lei"}, Counter(federal=1))
    )
    monkeypatch.setattr(
        reader,
        "cases",
        lambda: [
            ("MG", "almg", "A", "state", "Constituição de MG?", None),
            ("RJ", "alerj", "A", "state", "Constituição do RJ?", None),
        ],
    )
    monkeypatch.setattr(
        reader.subprocess,
        "check_output",
        lambda *a, **kw: (
            '{"hits":[["BR","unrelated"]],"article_keys":["1"],"query_mode":"lexical",'
            '"error":null,"elapsed_ms":24}\n'
            '{"hits":[],"article_keys":[],"query_mode":null,'
            '"error":"HTTP 500: query embed timeout","elapsed_ms":5010}'
        ),
    )
    report = reader.run("auto")
    assert [r["outcome"] for r in report["results"]] == ["missing_unit", "missing_unit"]
    assert [g["reader"] for g in report["breakdown"]] == [{"nonempty": 1}, {"error": 1}]

    assert report["results"][1]["elapsed_ms"] == 5010
    assert report["results"][1]["rank"] is None
    assert report["results"][1]["error"] == "HTTP 500: query embed timeout"
    assert report["catalogue_md5_before"] == report["catalogue_md5_after"]


def test_refuses_changed_catalogue_before_sending_queries(monkeypatch):
    from collections import Counter
    from overlay.eval import real_reader as reader

    monkeypatch.setattr(reader, "catalogue", lambda: ({"other": "lei"}, Counter(federal=1)))
    monkeypatch.setattr(reader.subprocess, "check_output", lambda *a, **kw: pytest.fail("sent query"))
    with pytest.raises(ValueError, match="fingerprint"):
        reader.run("auto", web="private-reader")
