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
