import importlib

qa = importlib.import_module("overlay.loader.answer")


def test_unknown_law_number_cannot_borrow_another_laws_articles(monkeypatch):
    doc = {
        "id": "law-123",
        "title": "Lei estadual de proteção",
        "number": "123",
        "jurisdiction": "br.sp.estadual",
        "articles": [{"number": "1", "text": "Dados da lei."}],
    }
    monkeypatch.setattr(qa, "documents", lambda root, **filters: [doc])
    assert (
        qa.retrieve(
            "Quais dados menciona o art. 1º da Lei 999/2000?", "br.sp.estadual", None
        )
        is None
    )


def test_named_statute_beats_other_documents_that_only_cite_it(monkeypatch):
    def record(title, summary, provision, kind="lei"):
        return dict(
            title=title,
            text=summary,
            doc_type=kind,
            number="123",
            jurisdiction="br.sp.estadual",
            articles=[{"number": "1", "text": provision}],
        )

    other = record(
        "Lei das Licenças",
        "Regula as licenças estaduais.",
        "O Código de Navegação e Portos de São Paulo prevê a licença para navegação nos portos.",
    )
    named = record(
        "Lei Estadual nº 123",
        "Aprova o Código de Navegação e Portos.",
        "A autoridade portuária fiscaliza os registros.",
    )
    monkeypatch.setattr(qa, "documents", lambda *args, **kwargs: [other, named])
    result = qa.retrieve(
        "Onde encontro o Código de Navegação e Portos de São Paulo?",
        "br.sp.estadual",
        None,
    )
    assert result and result[0] == named


def test_jurisdiction_and_boilerplate_alone_cannot_support_a_citation(monkeypatch):
    doc = dict(
        title="Lei Estadual",
        doc_type="lei",
        text="Estado de São Paulo",
        number="123",
        jurisdiction="br.sp.estadual",
        articles=[
            {"number": "1", "text": "O Estado de São Paulo institui as licenças."}
        ],
    )
    monkeypatch.setattr(qa, "documents", lambda *args, **kwargs: [doc])
    assert (
        qa.retrieve(
            "Em qual lei estadual de São Paulo está o tratado polar?",
            "br.sp.estadual",
            None,
        )
        is None
    )


def test_distance_purchase_search_distinguishes_withdrawal_from_defects(monkeypatch):
    defect = {
        "number": "X",
        "text": "O consumidor pode devolver o produto se houver defeito de fabricação.",
    }
    withdrawal = {
        "number": "Y",
        "text": "O consumidor pode desistir do contrato fora do estabelecimento comercial. A venda por telefone ou a domicílio permite o direito de arrependimento.",
    }
    doc = dict(
        title="Direitos do consumidor",
        number="900",
        doc_type="lei",
        text="Regula compras.",
        jurisdiction="br.federal",
        articles=[defect, withdrawal],
    )
    monkeypatch.setattr(qa, "documents", lambda *args, **kwargs: [doc])
    assert (
        qa.retrieve(
            "Quero devolver um produto comprado pela internet.", "br.federal", None
        )[1]
        == withdrawal
    )


def test_publisher_header_does_not_hide_named_instrument_acronym():
    doc = {"text": "CÂMARA DOS DEPUTADOS\nCentro de Documentação e Informação\nDECRETO-LEI Nº 88\nAprova o Estatuto das Áreas Verdes.\nO PRESIDENTE DA REPÚBLICA decreta:"}
    assert {"eav", "estatuto", "verde"} <= qa.subject_words(qa.subject_line(doc))


def test_requested_act_type_filter_distinguishes_primary_law_from_decree(monkeypatch):
    seen = {}
    def documents(_, **filters):
        seen.update(filters)
        return []
    monkeypatch.setattr(qa, "documents", documents)
    qa.retrieve("Qual é a lei paulista sobre concessões?", "br.sp.estadual", None)
    assert seen["kind"] == "lei"
    qa.retrieve("Onde encontro o decreto-lei de navegação?", "br.federal", None)
    assert seen["kind"] == "decreto.lei"


def test_general_subject_request_prefers_principal_scope_over_amending_cross_reference(monkeypatch):
    def doc(summary, article):
        return {"title": "Resolução da Agência", "number": "123", "doc_type": "resolucao",
                "jurisdiction": "br.cvm", "text": summary, "articles": [{"number": "1", "text": article}]}
    principal = doc("Dispõe sobre o licenciamento de terminais.", "Regula o licenciamento de terminais.")
    change = doc("Acrescenta à Resolução da Agência regras sobre o licenciamento de terminais.",
                 "O anexo prevê regras de licenciamento de terminais.")
    monkeypatch.setattr(qa, "documents", lambda *args, **kw: [change, principal])
    assert qa.retrieve("Qual resolução reúne as regras de licenciamento de terminais?", "br.cvm", None)[0] == principal
    assert qa.retrieve("Qual resolução acrescenta regras de licenciamento de terminais?", "br.cvm", None)[0] == change


def test_subordinate_legal_attribution_is_not_the_scope_of_the_act():
    doc = {"text": "Cria a praça pública, criada, respectivamente, pelos arts. 12 e 15 da Lei da Defesa das Águas."}
    assert "aguas" not in qa.subject_words(qa.subject_line(doc))


def test_named_plan_lookup_prefers_enacting_scope_over_deadline_extension(monkeypatch):
    def law(summary):
        return {"title": "Lei Municipal", "number": "123", "doc_type": "lei",
                "jurisdiction": "br.sp.municipal.sao_paulo", "text": summary,
                "articles": [{"number": "1", "text": "O Plano de Arborização entra em vigor."}]}
    extension = law("Prorroga o prazo previsto na Lei nº 54, que institui o Plano de Arborização.")
    named = law("Plano de Arborização.")
    principal = law("Aprova a política ambiental e o Plano de Arborização do Município.")
    monkeypatch.setattr(qa, "documents", lambda *args, **kwargs: [extension, named, principal])
    assert qa.retrieve("Qual lei municipal reúne o Plano de Arborização?", None, None)[0] == principal
    assert qa.subject_line(extension).endswith("Lei nº 54")


def test_general_and_tax_procedure_queries_resolve_their_own_statutes(monkeypatch):
    general = dict(title="Lei nº 100", number="100", jurisdiction="br.sp.estadual", doc_type="lei",
                   text="(Última atualização: ADI nº 60)\nRegula o processo administrativo no âmbito da administração estadual.",
                   articles=[{"number": "1", "text": "Disciplina procedimentos administrativos."}])
    tax = dict(general, title="Lei nº 200", number="200", text="Dispõe sobre o processo administrativo tributário.",
               articles=[{"number": "1", "text": "Regula o processo administrativo tributário."}])
    monkeypatch.setattr(qa, "documents", lambda *args, **kwargs: [tax, general])
    assert qa.retrieve("Qual a lei do processo administrativo estadual?", "br.sp.estadual", None)[0] == general
    assert qa.retrieve("Qual a lei do processo administrativo tributário?", "br.sp.estadual", None)[0] == tax


def test_operative_scope_can_identify_a_general_law_without_its_ementa(monkeypatch):
    general = dict(number="123", title="Lei nº 123", doc_type="lei", jurisdiction="br.sp.estadual",
                   text="Artigo 1.º - Esta lei regula os procedimentos administrativos que não tenham disciplina legal específica.",
                   articles=[{"number": "1", "text": "Procedimentos administrativos."}])
    special = dict(general, number="124", title="Lei nº 124", text="Regula o processo administrativo tributário.",
                   articles=[{"number": "1", "text": "Processo administrativo tributário."}])
    monkeypatch.setattr(qa, "documents", lambda *args, **kwargs: [special, general])
    assert qa.retrieve("Qual a lei sobre o processo administrativo estadual?", "br.sp.estadual", None)[0] == general
    assert qa.retrieve("Qual a lei sobre o processo administrativo tributário?", "br.sp.estadual", None)[0] == special


def test_current_charter_preference_is_limited_to_undated_requests(monkeypatch):
    import importlib
    module = importlib.import_module("overlay.loader.answer")
    common = dict(jurisdiction="br.sp.estadual", doc_type="constituicao",
                  title="Constituição Estadual", text="Constituição Estadual")
    old = dict(common, number="1905", status="revoked")
    current = dict(common, number="1989", status="in_force")
    monkeypatch.setattr(module, "documents", lambda *args, **kwargs: [old, current])
    monkeypatch.setattr(module, "articles", lambda doc: [{"text": doc["text"], "number": "1"}])
    question = "Onde leio a Constituição do Estado de São Paulo?"
    assert module.retrieve(question, common["jurisdiction"], None)[0] == current
    assert module.retrieve(question + " 1905", common["jurisdiction"], None)[0] == old
    assert module.retrieve(question, common["jurisdiction"], None, current_query=False)[0] == old
