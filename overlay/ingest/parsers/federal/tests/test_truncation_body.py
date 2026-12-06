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


def test_records_last_operative_line_before_dateline_and_signatories():
    end = "<p>Brasília, 1º de março de 1988.</p><p>JOSÉ SARNEY</p>"
    raw = RAW.replace(b"</body>", end.encode() + b"</body>")
    doc = candidate()
    for key in [doc, doc["articles"][-1]]:
        key["text"] += "\nBrasília, 1º de março de 1988.\nJOSÉ SARNEY"
    result = compare_body(raw, doc)
    assert result["status"] == "matched"
    assert result["last_operative_line"] == "Cláusula final."


def test_incomplete_source_is_unreviewable_even_if_parser_copied_it():
    for ending, number in [("Art. 3º Há uma lacuna.", "3"), ("Art. 2º", "2"),
                           ("Art. 2º ...", "2")]:
        lines = ["Art. 1º Abre crédito.", ending]
        raw = ("<html><body><p>" + "</p><p>".join(lines) + "</p></body></html>").encode()
        doc = {"text": "\n".join(lines), "articles": [
            {"number": n, "text": line} for n, line in zip(["1", number], lines)
        ]}
        assert compare_body(raw, doc)["status"] == "unreviewable"


def test_source_cut_mid_clause_even_when_html_is_closed():
    line = "Art. 1º O pagamento será devido quando o"
    raw = f"<html><body><p>{line}</p></body></html>".encode()
    value = compare_body(raw, {"articles": [{"number": "1", "text": line}], "text": line})
    assert value["status"] == "unreviewable"


def test_verified_overcount_preserves_quoted_text():
    lines = ["Art. 1º Passa a vigorar assim:", '"Art. 7º Primeira regra.',
             'Art. 8º Segunda regra."', "Art. 2º Vigora hoje."]
    raw = ("<html><body><p>" + "</p><p>".join(lines) + "</p></body></html>").encode()
    rows = [{"number": "1", "text": "\n".join(lines[:2])},
            {"number": "8", "text": lines[2]}, {"number": "2", "text": lines[3]}]
    result = compare_body(raw, {"articles": rows, "text": "\n".join(lines)})
    assert [f["category"] for f in result["findings"]] == ["index_overcount"]


def test_transcription_metadata_cannot_hide_an_extra_indexed_row():
    doc = candidate()
    doc["articles"].append({"number": "2", "text": "Art. 2º Duplicated.", "transcription_sha256": "fake"})
    result = compare_body(RAW, doc)
    assert result["status"] == "mismatch"
    assert any(f["kind"] == "invalid_attachment_rows" for f in result["findings"])


def test_attachment_suffix_needs_external_authentication():
    doc = candidate()
    extra = {"number": "anexo-fonte-1", "text": "Especificação publicada.",
             "transcription_sha256": "a" * 64, "source_sha256": "b" * 64,
             "source_url": "https://www.planalto.gov.br/attachment.pdf"}
    doc["articles"].append(extra)
    assert compare_body(RAW, doc)["status"] == "mismatch"
    doc["text"] += "\n\n" + extra["text"]
    assert compare_body(RAW, doc)["status"] == "unreviewable"
    doc["articles"].append({**extra, "number": "anexo-fonte-2"})
    doc["text"] += "\n\n" + extra["text"]
    assert compare_body(RAW, doc)["status"] == "mismatch"


def test_quoted_number_matches_next_operative_article():
    lines = ["Art. 2º Passam a vigorar:", '"Art. 2º Texto substituído.', "Art. 3º Outra disposição.",
             'Parágrafo único. Fim da citação."', "Art. 3º Entra em vigor."]
    lines.insert(0, "Art. 1º Objeto.")
    raw = ("<html><body><p>" + "</p><p>".join(lines) + "</p></body></html>").encode()
    doc = {"text": "\n".join(lines), "articles": [
        {"number": "1", "text": lines[0]}, {"number": "2", "text": "\n".join(lines[1:-1])},
        {"number": "3", "text": lines[-1]},
    ]}
    assert compare_body(raw, doc)["status"] == "matched"


def test_number_gap_retains_printed_headings_and_source_positions():
    lines = ["Decreto", "Art. 8º Regras gerais.", "Art. 90º Beneficiários.", "Art. 10 Disposições finais."]
    raw = ("<html><body>" + "".join(f"<p>{line}</p>" for line in lines) + "</body></html>").encode()
    doc = {"text": "\n".join(lines), "articles": [
        {"number": n, "text": line} for n, line in zip(("8", "90", "10"), lines[1:])
    ]}
    report = compare_body(raw, doc)
    assert report["status"] == "unreviewable"
    gap, = [g for g in report["source_gaps"] if g["kind"] == "number_gap"]
    assert (gap["before_line"], gap["after_line"]) == (2, 3)
    assert (gap["before_heading"], gap["after_heading"]) == tuple(lines[1:3])
