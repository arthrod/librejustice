from overlay.ingest.parsers.federal.annexes import text_gaps


def test_printed_table_ends_at_next_annex_or_depositary_clause():
    text = (
        "ANEXO I\nTABELA.\nANEXO II\nTABELA.\n"
        "A Secretaria-Geral da Associação será depositária do presente Protocolo."
    )
    assert text_gaps(text) == [
        {"reason": "empty_printed_table", "label": "TABELA.", "occurrence": 1},
        {"reason": "empty_printed_table", "label": "TABELA.", "occurrence": 2},
    ]


def test_occupied_table_and_existing_resolvable_terminal_label():
    assert not text_gaps("ANEXO I\nTABELAS\nCódigo | Valor\n10 | 23\nANEXO II\nOutra matéria")
    # Existing reviewed receipts resolve the exact terminal gap label.
    assert text_gaps("ANEXO I\nTABELAS.") == [{"reason": "heading_without_content", "label": "TABELAS."}]


def test_own_accompanying_document_absent_after_signatures():
    closing = "\nBrasília, 3 de maio de 1988; 167º da Independência e 100º da República.\nANA SILVA\nPedro da Costa"
    for required in ("estatutos, que acompanham este Decreto", "apenso por cópia ao presente Decreto", "que com este baixa"):
        text = f"Art. 1º O instrumento {required}, entra em vigor." + closing
        assert text_gaps(text) == [{"reason": "accompanying_document_absent", "label": required}]
        assert not text_gaps(text + "\nESTATUTOS\nArtigo 1º. As partes acordam o seguinte.")
    assert not text_gaps("Os autos do processo seguem em apenso." + closing)
