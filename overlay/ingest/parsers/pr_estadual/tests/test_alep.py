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
