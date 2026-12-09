import importlib

qa = importlib.import_module("overlay.loader.answer")


def test_dotted_thousands_article_resolves_to_the_full_number(monkeypatch):
    """Brazilian style writes article numbers with thousands dots (art. 1.022)."""
    civil = {
        "id": "urn:lex:br:federal:lei:2002-01-10;10406",
        "title": "Código Civil",
        "number": "10.406",
        "jurisdiction": "br.federal",
        "doc_type": "lei",
        "articles": [
            {"number": "1", "text": "Toda pessoa é capaz de direitos e deveres na ordem civil."},
            {"number": "1022", "text": "Alegando o titular do domínio a turbação ou esbulho..."},
        ],
    }
    monkeypatch.setattr(qa, "documents", lambda root, **filters: [civil])
    result = qa.retrieve(
        "O que diz o art. 1.022 do Código Civil sobre a proteção do possuidor?",
        "br.federal",
        None,
    )
    assert result and result[1]["number"] == "1022", (
        f"expected article 1022, got {result[1]['number'] if result else None}"
    )
