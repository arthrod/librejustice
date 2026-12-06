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
