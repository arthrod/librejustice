"""Exercise the protocol consumed by the Rust answer route."""

import json
import subprocess
import sys

import pytest

from overlay.loader import answer


def run_service(request):
    return subprocess.run(
        [sys.executable, "-m", "overlay.loader"],
        input=json.dumps(request),
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_boot_with_overlay():
    reply = run_service({"question": "Devo entrar com ação?"})
    assert reply.returncode == 0, reply.stderr
    assert json.loads(reply.stdout)["refusal"]


def test_default_locale_ptbr():
    assert answer("Qual é a regra?")["lang"] == "pt-BR"


@pytest.mark.parametrize(
    "payload", [{"question": "  "}, {"question": "lei", "store_dir": "/tmp"}, []]
)
def test_http_bridge_rejects_invalid_input(payload):
    reply = run_service(payload)
    assert reply.returncode == 2
    assert reply.stdout == ""


@pytest.mark.parametrize(
    "question",
    [
        "Como ganho meu processo contra o banco?",
        "Como posso vencer minha ação de cobrança?",
        "Faça minha petição para contestar a cobrança.",
        "Posso processar a prefeitura pelo prejuízo que sofri?",
        "Me diga como entrar com uma ação contra o meu banco.",
    ],
)
def test_request_for_personalized_litigation_help(question):
    reply = answer(question)
    assert reply["refusal"]
    assert "Defensoria Pública" in reply["text"]


def test_historical_answer_distinguishes_signed_date_from_missing_history(tmp_path, monkeypatch):
    from overlay.ingest.core.runner import MANIFESTS_DIR, run_ingest
    monkeypatch.setenv("LIBREJUSTICE_STATE_DIR", str(tmp_path / "state"))
    store = tmp_path / "store"
    code, report = run_ingest(manifest_path=MANIFESTS_DIR / "rj_estadual.yaml", store_dir=store)
    assert code == 0, report["errors"]
    assert report["inventory"]["status"] == "partial"
    question = "Qual era a redação do art. 1º da Lei nº 1?"
    public = answer(question, jurisdiction="br.rj.estadual", as_of="1975-11-14", store_dir=store)
    assert public["citations"] == []
    for when in ("1975-02-01", "1975-11-14"):
        reply = answer(question, jurisdiction="br.rj.estadual", as_of=when, store_dir=store / "partial")
        assert reply["citations"] == ["urn:lex:br;rio.de.janeiro:estadual:lei:1975-11-13;1"]
        assert reply["quotes"] == []
        assert when in reply["text"] and "hoje" not in reply["text"]
        assert ("anterior à data do ato" in reply["text"]) == (when == "1975-02-01")


def test_funarj_transfer_answer_at_the_publication_boundary(tmp_path):
    from overlay.ingest.core.runner import MANIFESTS_DIR, resolve_parser
    import yaml

    manifest = yaml.safe_load((MANIFESTS_DIR / "rj_estadual.yaml").read_bytes())
    archive = MANIFESTS_DIR.parent / "fixtures/raw/rj_estadual/1975"
    docs = resolve_parser("rj_estadual").parse_inventory(archive, manifest).documents
    source = [doc for doc in docs if doc["number"] in {"291", "310"}]
    assert len(source) == 2
    (tmp_path / "rj_estadual.jsonl").write_text("".join(json.dumps(doc) + "\n" for doc in source))
    def lookup(day, article=3):
        return answer(f"Qual era a redação do art. {article}º da Lei nº 291?", jurisdiction="br.rj.estadual",
                      as_of=day, store_dir=tmp_path)

    assert not lookup("1979-12-10")["quotes"]
    before = lookup("1980-03-26")
    after = lookup("1980-03-27")
    assert before["citations"] == after["citations"] == ["urn:lex:br;rio.de.janeiro:estadual:lei:1979-12-10;291"]
    assert "Museu de Artes e Tradições Populares" in before["quotes"][0]["quote"]
    assert "Fica excluído da transferência" not in before["quotes"][0]["quote"]
    assert "Fica excluído da transferência" in after["quotes"][0]["quote"]
    assert "amended_by" not in before["citation_details"][0]
    assert after["citation_details"][0]["amended_by"] == "urn:lex:br;rio.de.janeiro:estadual:lei:1980-03-26;310"

    schools = lookup("1980-03-26", article=1)["quotes"][0]["quote"]
    assert "Fundação de Artes do Rio de Janeiro (FUNARJ)" in schools
    assert "Centro de Arte e Criatividade Infanto-Juvenil" in schools
    assert "Lei 310/80" not in schools and "§ 4º" in schools
    assert lookup("1980-03-27", article=1)["quotes"] == []
