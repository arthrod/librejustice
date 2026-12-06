import pytest
from overlay.ingest.parsers.pr_estadual.alep import validate_result


def test_total_and_repeated_rows_have_different_meanings():
    row = {"codigo": 27, "ano": 2002, "codigoTipoNormaLegal": 2}
    response = {"sucesso": True, "lista": [row, {**row, "conclusaoMovimentacao": "Republicada"}],
                "totalRegistrosSemLimitador": 2}
    assert len(validate_result(response, 2, year=2002)) == 2
    with pytest.raises(ValueError, match="truncated"):
        validate_result(dict(response, totalRegistrosSemLimitador=3), 2)
    with pytest.raises(ValueError, match="type"):
        validate_result(response, 5)
    with pytest.raises(ValueError, match="year"):
        validate_result(response, 2, year=2003)


def test_entire_three_type_snapshot_matches_independent_unlimited_probes():
    from pathlib import Path
    import json
    from overlay.ingest.parsers.pr_estadual.alep import audit
    root = Path(__file__).resolve().parents[5] / "overlay/inventories/pr_estadual/alep"
    results = audit(root)
    assert results == json.loads((root / "summary.json").read_bytes())
    assert [(row["captured_rows"], row["unique_publisher_ids"]) for row in results.values()] == [
        (25479, 25050), (308, 296), (88, 88)]
    assert all(row["unreconciled_rows"] == 0 for row in results.values())


def test_refresh_matches_frozen_api_and_diff_detects_republications(tmp_path):
    import gzip
    import json
    from pathlib import Path
    from overlay.ingest.parsers.pr_estadual.alep_refresh import refresh, changes
    from overlay.ingest.parsers.pr_estadual.alep import audit
    fixture = Path(__file__).resolve().parents[5] / "overlay/inventories/pr_estadual/alep"
    ledger = json.loads((fixture / "receipts.json").read_bytes())
    calls = []
    def source(url, fields):
        calls.append(fields)
        meta = next(x for x in ledger.values() if x["request"] == fields and x["url"] == url)
        return gzip.decompress((fixture / "blobs" / (meta["sha256"] + ".gz")).read_bytes())
    output = tmp_path / "new-observation"
    refresh(output, source)
    assert len(calls) == 6 and audit(output) == audit(fixture)
    with pytest.raises(FileExistsError):
        refresh(output, source)
    assert len(calls) == 6
    assert changes(fixture, output) == {"added": [], "removed": [], "changed": {}}


def test_movement_diff_retains_changed_fields_and_pairings():
    from overlay.ingest.parsers.pr_estadual.alep_refresh import compare
    older = {"1/1": [{"x": 1, "y": 1}, {"x": 2, "y": 2}], "1/2": [{"foo": "a"}]}
    newer = {"1/1": [{"x": 1, "y": 2}, {"x": 2, "y": 1}], "1/2": [{"foo": "b"}], "2/5": [{}]}
    assert compare(older, newer) == {"added": ["2/5"], "removed": [],
                                      "changed": {"1/1": ["movement_row_association"], "1/2": ["foo"]}}


def test_second_six_request_observation_has_identical_bytes_at_later_times():
    import json
    from datetime import datetime
    from pathlib import Path
    root = Path(__file__).resolve().parents[5] / "overlay/inventories/pr_estadual/alep"
    first, second = (json.loads((root / name).read_bytes()) for name in ("receipts.json", "repeat-receipts.json"))
    assert first.keys() == second.keys() and len(first) == 6
    for key, before in first.items():
        after = second[key]
        assert before["url"] == after["url"] and before["request"] == after["request"]
        assert before["sha256"] == after["sha256"]
        assert datetime.fromisoformat(after["fetched_at"]) > datetime.fromisoformat(before["fetched_at"])


def test_diff_refuses_self_consistent_truncation_and_wrong_filter(tmp_path):
    import gzip
    import hashlib
    import json
    import shutil
    from pathlib import Path
    from overlay.ingest.parsers.pr_estadual.alep_refresh import changes
    original = Path(__file__).resolve().parents[5] / "overlay/inventories/pr_estadual/alep"
    copy = tmp_path / "snapshot"
    shutil.copytree(original, copy)
    ledger = json.loads((copy / "receipts.json").read_bytes())
    meta = ledger["type-2"]
    response = json.loads(gzip.decompress((copy / "blobs" / (meta["sha256"] + ".gz")).read_bytes()))
    response["lista"].pop()
    response["totalRegistrosSemLimitador"] -= 1
    body = json.dumps(response).encode()
    meta["sha256"] = hashlib.sha256(body).hexdigest()
    (copy / "blobs" / (meta["sha256"] + ".gz")).write_bytes(gzip.compress(body))
    (copy / "receipts.json").write_text(json.dumps(ledger))
    with pytest.raises(ValueError, match="independent"):
        changes(original, copy)
