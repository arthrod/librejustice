import pytest

from overlay.eval.dataset import ROOT


def test_native_comparison_requires_publisher_and_exact_bounds():
    entry = ROOT / "eval/run_http_dated.py"
    assert entry.is_file(), "The release gate must exercise native PostgreSQL-backed HTTP reads"
    from overlay.eval.run_http_dated import validate_native

    case = {"article": "6", "expected_text_contains": "Parágrafo único", "expected_text_excludes": "redação anterior"}
    actual = {"number": "6", "source_url": "https://www.al.sp.gov.br/lei", "status": "in_force",
              "valid_from": "2003-07-27", "text": "Artigo 6. Parágrafo único."}
    validate_native(actual, case, actual["source_url"], "in_force", "2003-07-27", None)
    for change in ({"source_url": "https://example.com/inventado"}, {"valid_from": None},
                   {"valid_to": "2003-08-01"}, {"status": "superseded"}, {"text": "redação anterior"}):
        with pytest.raises(ValueError):
            validate_native(actual | change, case, actual["source_url"], "in_force", "2003-07-27", None)


def test_native_unavailable_requires_provenance_and_withholds_historical_text():
    from overlay.eval import run_http_dated as gate

    assert hasattr(gate, "validate_unavailable"), "Validate the structured native result for DL-7"
    case = {"article": "52", "as_of": "2021-07-31", "expected_text_contains": "sanções administrativas"}
    source_url = "https://www2.camara.leg.br/republicacao.html"
    observed = "2026-12-02"
    row = {
        "number": "52", "as_of": case["as_of"], "observed_on": observed, "source_url": source_url,
        "status": "unknown", "history": "unavailable", "text": None, "valid_from": None, "valid_to": None,
        "versions": [], "note": "Histórico indisponível. A cópia consultada menciona sanções administrativas.",
    }
    gate.validate_unavailable(row, case, source_url, observed)
    for change in (
        {"as_of": observed}, {"observed_on": case["as_of"]}, {"number": "65"},
        {"source_url": None}, {"status": "in_force"}, {"history": "verified"},
        {"valid_from": "2018-08-14"}, {"valid_to": observed}, {"versions": [{"status": "in_force"}]},
        {"text": "O artigo estava em vigor."}, {"note": ""},
        {"note": "As sanções administrativas estavam em vigor na data consultada."},
    ):
        with pytest.raises(ValueError):
            gate.validate_unavailable(row | change, case, source_url, observed)
    for required in ("text", "valid_from", "valid_to", "versions"):
        with pytest.raises(ValueError):
            gate.validate_unavailable({k: v for k, v in row.items() if k != required}, case, source_url, observed)


def test_metadata_only_dated_gate_requires_answer_and_two_exact_native_misses(tmp_path, monkeypatch):
    import json
    from overlay.eval import run_http_dated as gate
    from overlay.loader import answer

    doc = json.loads((ROOT / "eval/dl7_partial.json").read_text())
    (tmp_path / "federal.jsonl").write_text(json.dumps(doc))
    case = gate.dated_cases()["DL-7"]
    question = next(q["question"] for q in gate.read_questions(ROOT / "eval/questions.yaml")
                    if q["id"] == "DL-7")
    observed = doc["fetched_at"][:10]
    paths = []
    native = {"detail": "not_found"}

    def replay(base, path, key=None, payload=None, expected=200):
        if payload:
            assert path == "/api/overlay/answer" and expected == 200
            return answer(**payload, store_dir=tmp_path)
        assert expected == 404 and key == "credential"
        paths.append(path)
        return native

    monkeypatch.setattr(gate, "request", replay)
    gate.verify_case("offline", "credential", case, question, doc)
    assert paths == ["/api/norm/br/lei-n-13-709/52?as_of=" + day for day in (case["as_of"], observed)]
    native["detail"] = "no_version_at_date"
    with pytest.raises(ValueError, match="absent native document"):
        gate.verify_case("offline", "credential", case, question, doc)
    with pytest.raises(ValueError, match="full-text publication"):
        gate.verify_case("offline", "credential", gate.dated_cases()["DL-1"], question, doc)
    with pytest.raises(ValueError, match="metadata-only partial republication"):
        gate.verify_case("offline", "credential", case, question, doc | {"availability": "full_text"})
