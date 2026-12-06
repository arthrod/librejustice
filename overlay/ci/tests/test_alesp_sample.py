from collections import Counter

from overlay.ci.alesp_sample import sample


def test_each_tier_covers_rare_strata_and_is_invariant_to_input_order():
    rows = [(str(i), "A", 1980 if i < 7 else 1990, "lei") for i in range(8)]
    rows += [("8", "A", 1980, "constituicao"), ("9", "B", 1990, "decreto")]
    result = sample(rows, 4, "test")
    assert result == sample(reversed(rows), 4, "test")
    assert Counter(row[1] for row in result) == {"A": 4, "B": 1}
    assert {"7", "8", "9"} <= {row[0] for row in result}


def test_frozen_sample_keeps_missing_records_and_rejects_duplicate_ids(tmp_path):
    import gzip
    import hashlib
    import json

    import pytest

    from overlay.ci import alesp_sample

    inventory = tmp_path / "inventory"
    inventory.mkdir()
    xml = ("<normas>" + "".join(
        f"<norma><idNorma>{key}</idNorma><idTipo>9</idTipo><data>1980-01-01</data>"
        f"<numero>{key}</numero><urlFicha>https://www.al.sp.gov.br/norma/{key}</urlFicha></norma>"
        for key in ("1", "2")
    ) + "</normas>").encode()
    (inventory / "normas.xml.gz").write_bytes(gzip.compress(xml))
    (inventory / "summary.json").write_text(json.dumps({
        "sha256": hashlib.sha256(xml).hexdigest(), "inventory_count": 2}))
    snapshot = tmp_path / "sp_estadual.jsonl"
    record = {"id_norma": "1", "source_url": "https://www.al.sp.gov.br/repositorio/source.html"}
    snapshot.write_text(json.dumps(record) + "\n")
    rows = {r["id_norma"]: r for r in alesp_sample.frozen_sample(tmp_path, inventory)}
    assert rows["1"]["record"] == record
    assert rows["2"]["record"] is None
    assert rows["2"]["inventory_url"] == "https://www.al.sp.gov.br/norma/2"

    snapshot.write_text(snapshot.read_text() * 2)
    with pytest.raises(ValueError, match="duplicate sampled"):
        alesp_sample.frozen_sample(tmp_path, inventory)


def test_comparison_catalogue_checks_uniqueness_against_unsampled_acts(tmp_path):
    import gzip
    import hashlib
    import json

    from overlay.ci import alesp_sample

    subject = "This is a sufficiently long catalogue subject for demonstration"
    rows = [("1", "0", subject), ("2", "0", subject), ("3", "0", subject + " three"),
            ("4", "100", "Once"), ("5", "101", "Twice"), ("6", "101", "Twice")]
    xml = ("<normas>" + "".join(
        f"<norma><idNorma>{key}</idNorma><idTipo>21</idTipo><data>1980-01-01</data>"
        f"<numero>{number}</numero><ementa>{ementa}</ementa><complemento>A</complemento></norma>"
        for key, number, ementa in rows
    ) + "</normas>").encode()
    (tmp_path / "normas.xml.gz").write_bytes(gzip.compress(xml))
    (tmp_path / "summary.json").write_text(json.dumps({
        "sha256": hashlib.sha256(xml).hexdigest(), "inventory_count": len(rows)}))
    selected = alesp_sample.comparison_catalogue({"1", "3", "4", "5"}, tmp_path)
    assert selected["1"]["unique_subject"] is False
    assert selected["3"]["unique_subject"] is True
    assert selected["4"]["unique_registration"] is True
    assert selected["5"]["unique_registration"] is False
    assert selected["4"]["complement"] == "A"
