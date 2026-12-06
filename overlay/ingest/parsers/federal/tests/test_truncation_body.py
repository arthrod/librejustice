from overlay.ingest.parsers.federal.truncation_body import compare_body


RAW = """<html><body><p>Decreto</p><p>Art. 1º Abre crédito.</p>
<p>Parágrafo único. Observem-se os limites.</p><p>Art. 2º Vigora hoje.</p>
<table><tr><th>Valor</th><td>120</td><td>120</td></tr></table>
<p>Cláusula final.</p></body></html>""".encode()


def candidate():
    articles = [
        {"number": "1", "text": "Art. 1º Abre crédito.\nParágrafo único. Observem-se os limites."},
        {"number": "2", "text": "Art. 2º Vigora hoje.\nValor 120 120\nCláusula final."},
    ]
    return {"articles": articles, "text": "Decreto\n" + "\n".join(a["text"] for a in articles)}


def test_full_body():
    assert compare_body(RAW, candidate())["status"] == "matched"


def test_truncated_indexed_article_with_intact_document():
    doc = candidate()
    doc["articles"][0]["text"] = "Art. 1º Abre crédito."
    assert compare_body(RAW, doc)["status"] == "mismatch"


def test_missing_publication_tail():
    doc = candidate()
    doc["text"] = doc["text"].removesuffix("Cláusula final.")
    assert compare_body(RAW, doc)["status"] == "mismatch"


def test_lost_repeated_table_cell():
    doc = candidate()
    doc["text"] = doc["text"].replace("120 120", "120")
    assert compare_body(RAW, doc)["status"] == "mismatch"


def test_overcount():
    doc = candidate()
    doc["articles"].append(doc["articles"][0])
    assert compare_body(RAW, doc)["status"] == "mismatch"
