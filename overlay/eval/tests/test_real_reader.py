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
        lambda *a, **kw: '[[["BR", "unrelated"]], null]\n[[], "HTTP 500"]',
    )
    report = reader.run("auto")
    assert [r["outcome"] for r in report["results"]] == ["missing_unit", "missing_unit"]
    assert [g["reader"] for g in report["breakdown"]] == [{"nonempty": 1}, {"error": 1}]
