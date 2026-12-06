import json

from overlay.loader import answer, export_corpus
from overlay.loader.corpus import OVERLAY


def test_export_prepares_reusable_full_text_snapshot(tmp_path, monkeypatch):
    store = tmp_path / "store"
    state = tmp_path / "state"
    store.mkdir()
    monkeypatch.setenv("LIBREJUSTICE_STATE_DIR", str(state))
    record = json.loads(
        (OVERLAY / "fixtures/raw/fixture_stub/sample.json").read_text()
    )["records"][0]
    file = store / "stub.jsonl"
    file.write_text(json.dumps(record) + "\n")
    export_corpus(store, state)
    snapshots = list((state / "ingest").glob("*.sqlite"))
    assert len(snapshots) == 1
    published = snapshots[0].stat()
    assert answer("Qual a lei 100?", store_dir=store)["citations"] == [record["id"]]
    assert snapshots[0].stat().st_mtime_ns == published.st_mtime_ns

    # An atomic ingest replacement with the same id must invalidate the previous snapshot.
    update = store / "update"
    update.write_text(
        json.dumps(
            {**record, "availability": "metadata_only", "articles": [], "text": ""}
        )
        + "\n"
    )
    update.replace(file)
    assert answer("Qual a lei 100?", store_dir=store)["citations"] == []


def test_explicit_document_type_filters_before_the_candidate_limit(tmp_path):
    import sqlite3
    from overlay.loader.snapshot import build, query

    store = tmp_path / "store"
    store.mkdir()
    def act(number, kind):
        return {"id": str(number), "number": str(number), "jurisdiction": "br.sp.estadual",
                "doc_type": kind, "title": "Licenciamento", "text": "Regula o licenciamento."}
    decrees = [act(i, "decreto") for i in range(70)]
    statute = dict(act(100, "lei"), title="Lei estadual", text="Temas diversos. " * 200 + "Licenciamento.")
    (store / "sp_estadual.jsonl").write_text("".join(json.dumps(d) + "\n" for d in [*decrees, statute]))
    database = tmp_path / "search.sqlite"
    with sqlite3.connect(database) as db:
        build(db, store, lambda doc: None, "signature")
    assert list(query(database, {"licenciamento"}, jurisdiction="br.sp.estadual", kind="lei")) == [statute]


def test_older_search_snapshot_still_filters_by_kind(tmp_path):
    import sqlite3
    from overlay.loader.snapshot import query

    database = tmp_path / "legacy.sqlite"
    doc = {"id": "a", "doc_type": "lei"}
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE docs(id TEXT, jurisdiction TEXT, number TEXT, payload TEXT)")
        db.execute("INSERT INTO docs VALUES(?,?,?,?)", ("a", "br.federal", "10", json.dumps(doc)))
    assert list(query(database, number="10", kind="lei")) == [doc]
    assert not list(query(database, number="10", kind="decreto"))


def test_generic_lei_includes_complementary_legislation(tmp_path):
    import sqlite3
    from overlay.loader.snapshot import build, query

    store = tmp_path / "store"
    store.mkdir()
    doc = dict(id="a", number="15", jurisdiction="br.sp.estadual", doc_type="lei.complementar",
               title="Lei Complementar", text="Disciplina o licenciamento.")
    (store / "state.jsonl").write_text(json.dumps(doc) + "\n")
    database = tmp_path / "index.sqlite"
    with sqlite3.connect(database) as db:
        build(db, store, lambda doc: None, "signature")
    assert list(query(database, {"licenciamento"}, kind="lei")) == [doc]
    assert not list(query(database, {"licenciamento"}, kind="decreto"))


def test_long_statute_matching_both_terms_survives_short_name_matches(tmp_path):
    import sqlite3
    from overlay.loader.answer import subject_line
    from overlay.loader.snapshot import build, query

    records = [
        dict(id=str(i), number=str(i), jurisdiction="br.sp.estadual", doc_type="lei",
             title="Conselho administrativo" if i % 2 else "Processo",
             text="Institui o conselho. " + "disposição " * 65 + "processo administrativo.")
        for i in range(140)
    ]
    subject = "Regula o processo administrativo no âmbito da Administração Pública Estadual"
    statute = dict(records[0], id="principal", title="Lei estadual",
                   text="(Última atualização: ADI - STF nº 6019)\n" + subject + "\n" + "disposição " * 500)
    assert subject_line(statute) == subject
    (tmp_path / "source.jsonl").write_text("".join(json.dumps(d) + "\n" for d in [*records, statute]))
    index = tmp_path / "index.sqlite"
    with sqlite3.connect(index) as db:
        build(db, tmp_path, lambda doc: None, "signature")
    hits = list(query(index, {"processo", "administrativo"}, kind="lei"))
    assert sum(hit["id"] == "principal" for hit in hits) == 1
    assert len(hits) > 1


def test_partial_republication_is_only_an_identified_status_observation(tmp_path, monkeypatch):
    from overlay.loader.corpus import documents

    record = json.loads((OVERLAY / "eval/dl7_partial.json").read_text())
    path = tmp_path / "federal.jsonl"
    path.write_text(json.dumps(record))
    state = tmp_path / "state"
    monkeypatch.setenv("LIBREJUSTICE_STATE_DIR", str(state))
    monkeypatch.setenv("JL_FIXED_NOW", "2026-12-02T00:00:00Z")
    assert export_corpus(tmp_path, state) == []
    assert list(documents(tmp_path, state, number="13709")) == []
    day = "2021-07-31"

    def ask(subject, **kwargs):
        return answer(f"Na republicação parcial, {subject}?", store_dir=tmp_path,
                      as_of=kwargs.pop("as_of", day), **kwargs)

    for subject in ("o art. 52 da LGPD valia", "o art. 52 da Lei nº 13.709/2018 valia"):
        reply = ask(subject)
        assert reply["citations"] == [record["id"]]
        assert reply["citation_details"] == [{
            "doc_id": record["id"], "article": "52", "status": "unknown", "history": "unavailable",
            "effective_from": None, "effective_to": None,
        }]
        assert reply["quotes"] == []
        assert "sanções administrativas" in reply["text"]
    for subject in ("o art. 65 da LGPD valia", "a LGPD valia", "o art. 52 valia",
                    "o art. 52 da LGPD e do CDC valia", "o art. 52 da LGPD Lei 1234 valia",
                    "o art. 52 da Lei estadual 13.709 valia", "o art. 52 da Lei nº 13.709/2001 valia", "o art. 52 e o artigo 65 da LGPD valiam",
                    "os arts. 52 e 65 da LGPD valiam"):
        assert ask(subject)["citations"] == []
    assert ask("o art. 52 da LGPD valia", as_of="2026-12-02")["citations"] == []
    assert ask("o art. 52 da LGPD valia", jurisdiction="br.sp.estadual")["citations"] == []
    advice = ask("devo processar pela LGPD, art. 52")
    assert advice["refusal"] and advice["citations"] == []
    assert answer("Art. 52 da LGPD?", store_dir=tmp_path, as_of=day)["citations"] == []
    for changed in ({"publication_gaps": []}, {"capture": dict(record["capture"], role="inventory")}):
        path.write_text(json.dumps(record | changed))
        assert ask("o art. 52 da LGPD valia")["citations"] == []
    path.write_text(json.dumps(record) + "\n" + json.dumps(record | {"publication_gaps": []}))
    assert ask("o art. 52 da LGPD valia")["citations"] == []


def test_numbered_state_law_lookup_honors_registered_kind_and_year(tmp_path, monkeypatch):
    record = json.loads((OVERLAY / "fixtures/raw/fixture_stub/sample.json").read_text())["records"][0]
    monkeypatch.setenv("LIBREJUSTICE_STATE_DIR", str(tmp_path / "state"))
    ordinary = {**record, "doc_type": "lei_ordinaria", "year": 2024}
    complementary = {**ordinary, "doc_type": "lei_complementar", "id": record["id"] + "-lc"}
    (tmp_path / "state-laws.jsonl").write_text("\n".join(map(json.dumps, [ordinary, complementary])))
    for label, expected in (("ordinária", ordinary), ("complementar", complementary)):
        question = f"Qual a lei {label} nº 100/2024?"
        assert answer(question, store_dir=tmp_path)["citations"] == [expected["id"]]
        assert answer(question.replace("2024", "2025"), store_dir=tmp_path)["citations"] == []
    assert answer("Qual a lei nº 100/2024?", store_dir=tmp_path)["citations"]


def test_named_table_uses_the_schedule_even_when_an_article_mentions_it(tmp_path, monkeypatch):
    record = json.loads((OVERLAY / "fixtures/raw/fixture_stub/sample.json").read_text())["records"][0]
    record["articles"] = [
        {"number": "1", "text": "Art. 1º Aplica-se a Tabela II."},
        {"number": "tabela-ii", "text": "TABELA II\nTaxa judiciária"},
    ]
    record["text"] = "\n".join(a["text"] for a in record["articles"])
    (tmp_path / "laws.jsonl").write_text(json.dumps(record))
    monkeypatch.setenv("LIBREJUSTICE_STATE_DIR", str(tmp_path / "state"))
    reply = answer("Qual a Tabela II da Lei nº 100?", store_dir=tmp_path)
    assert reply["citation_details"][0]["article"] == "tabela-ii"
    assert reply["text"].splitlines()[0].endswith(", Tabela II.")
    assert reply["quotes"][0]["quote"] == record["articles"][1]["text"]
    assert answer("Qual a Tabela III da Lei nº 100?", store_dir=tmp_path)["citations"] == []
