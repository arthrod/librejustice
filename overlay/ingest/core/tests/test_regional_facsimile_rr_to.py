"""Verify the SEFAZ scan and the ANA annotated copy through normal ingestion."""
import json
from pathlib import Path

from overlay.ingest.core.__main__ import main


def ingest(uf, tmp_path):
    source = f"{uf}_estadual"
    assert main(["--source", source, "--store-dir", str(tmp_path)]) == 0
    return json.loads((tmp_path / f"{source}.jsonl").read_text())


def test_rr_visually_reviewed_tax_exemption(tmp_path):
    doc = ingest("rr", tmp_path)
    assert doc["id"] == "urn:jl:rr_estadual:lei:2024-03-13;1956"
    assert doc["publication_date"] == "2024-03-13"
    assert doc["capture"]["role"] == "original_text"
    assert doc["consolidated"] is False
    assert doc["status"] == "unknown"
    assert [article["number"] for article in doc["articles"]] == ["1", "2", "3"]
    assert "Lei Federal nº 14.620, de 13 de julho de 2023" in doc["articles"][0]["text"]
    assert "I - tenham como fato gerador a transferência das unidades" in doc["articles"][1]["text"]
    assert "incisos I a IV do caput do art. 6º" in doc["articles"][1]["text"]
    assert doc["articles"][2]["text"] == "Art. 3º Esta Lei entra em vigor na data de sua publicação."


def test_to_annotated_ana_copy(tmp_path):
    doc = ingest("to", tmp_path)
    assert doc["id"] == "urn:jl:to_estadual:lei:2002-03-22;1307"
    assert "publication_date" not in doc
    assert doc["capture"]["role"] == "consolidated_text"
    assert doc["consolidated"] is True
    assert doc["status"] == "unknown"
    assert [art["number"] for art in doc["articles"]] == list(map(str, range(1, 42)))
    articles = {int(art["number"]): art for art in doc["articles"]}
    assert "Publicado no Diário Oficial nº 1156" in doc["text"]
    assert "bacias hidrográficas localizadas em outros estados" in articles[9]["text"]
    assert "3.325, de 26/12/2017" in " ".join(articles[9]["editorial_notes"])
    assert "3.325" not in articles[9]["text"]
    for clause in ("I - Conselho Estadual", "II - Comitês", "III - Agências", "IV - órgãos"):
        assert clause in articles[31]["text"]
    assert "estabelecidos em Decreto" not in articles[31]["text"]
    assert "2.097, de 13/07/2009" in " ".join(articles[31]["editorial_notes"])
    for number in (38, 39):
        assert articles[number]["text"] == f"Art. {number}."
        assert "2.089, de 9/07/2009" in " ".join(articles[number]["editorial_notes"])
    notes = articles[39]["editorial_notes"]
    assert len(notes) == 11
    assert notes[7].startswith("a) da ajuda e cooperação")
    assert notes[-1].startswith("Parágrafo único.")
    assert all(note.endswith("(Revogado pela Lei nº 2.089, de 9/07/2009)") for note in notes)
    assert "É instituído o Fundo Estadual de Recursos Hídricos" not in doc["text"]
    assert "Constituem receitas do FERH" not in doc["text"]
    assert "estabelecidos em Decreto" not in doc["text"]
    assert "Revogado pela Lei" not in doc["text"]
    assert "celebrar consórcios" in articles[40]["text"]
    assert "em vigor" in articles[41]["text"]


def test_rr_rejects_incomplete_reviewed_transcription(tmp_path, monkeypatch, capsys):
    assert ingest("rr", tmp_path)["availability"] == "full_text"
    output = tmp_path / "rr_estadual.jsonl"
    before = output.read_bytes()
    capsys.readouterr()
    read_bytes = Path.read_bytes

    def drop_inciso(path):
        data = read_bytes(path)
        if path.name == "rr-1956.txt":
            return b"".join(line for line in data.splitlines(keepends=True)
                            if not line.startswith(b"II -"))
        return data

    monkeypatch.setattr(Path, "read_bytes", drop_inciso)
    assert main(["--source", "rr_estadual", "--store-dir", str(tmp_path)]) != 0
    errors = json.loads(capsys.readouterr().out)["errors"]
    assert any("Reviewed transcription" in error for error in errors)
    assert output.read_bytes() == before
