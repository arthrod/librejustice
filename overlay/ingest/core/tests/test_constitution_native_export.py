"""Reconcile frozen editions with the ordinary normalized and native outputs."""
import json
import shutil

import pytest

from overlay.ingest.constitutions import INVENTORY
from overlay.ingest.core.__main__ import main
from overlay.native.export import export


@pytest.mark.parametrize(("uf", "complete"), [("BA", True), ("PR", False), ("DF", True)])
def test_constitutions_through_native_export(uf, complete, tmp_path, capsys):
    source = f"{uf.lower()}_constitutions"
    receipts = {}
    for receipt_path in (INVENTORY / uf).rglob("receipt.json"):
        receipt = json.loads(receipt_path.read_bytes())
        receipts[receipt["source_url"]] = receipt
    args = ["--source", source, "--store-dir", str(tmp_path)]
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["index_count"] is None
    assert report["full_text"] == (len(receipts) if complete else 0)
    assert report["metadata_only"] == (0 if complete else len(receipts))
    path = tmp_path / f"{source}.jsonl"
    docs = [json.loads(line) for line in path.read_bytes().splitlines()]
    assert len({d["id"] for d in docs}) == len(docs) == len(receipts)
    for doc in docs:
        receipt = receipts[doc["source_url"]]
        assert doc["status"] == "unknown"
        assert doc["capture"]["sha256"] == receipt["source_sha256"]
        assert doc["edition_evidence"]["coverage"] == receipt["coverage"]
        if uf == "DF":
            assert doc["edition_evidence"]["amendment_cutoff"] is None
            assert doc["edition_evidence"]["observed_amendment"] == 135
        if not complete:
            assert doc["capture"]["role"] == "original_text"
            assert (doc["text"], doc["articles"]) == ("", [])
    state = tmp_path / "native"
    export([path], state)
    native = [json.loads(p.read_bytes()) for p in (state / "ingest/corpus").glob("*.json")]
    assert len(native) == report["full_text"]
    for edition in native:
        receipt = receipts[edition["source_url"]]
        assert receipt["edition"] in edition["title"]
        assert edition["nature"] == ("lei_organica" if uf == "DF" else "constituicao_estadual")
        articles = edition["articles"]
        assert all(v["status"] == "unknown" for a in articles for v in a["versions"])
        first = [a for a in articles if a["num"] == "1"]
        assert len({a.get("num_key", a["num"]) for a in first}) >= 2
        last = "60" if uf == "DF" else "66"
        assert any(a["num"] == last and "transit" in a["title_path"].lower() for a in articles)
        if uf == "BA":
            article = next(a for a in articles if a["num"] == "100")
            wording = " ".join(article["versions"][0]["texte"].split())
            expected = "em 1º de janeiro" if receipt["amendment_cutoff"] == 12 else "no dia 6 de janeiro"
            assert expected in wording


def test_added_catalogue_entry_cannot_become_a_full_edition(tmp_path, capsys):
    folder = tmp_path / "BA"
    shutil.copytree(INVENTORY / "BA", folder)
    args = ["--source", "ba_constitutions", "--raw-input", str(folder), "--store-dir", str(tmp_path)]
    assert main(args) == 0
    capsys.readouterr()
    store = tmp_path / "ba_constitutions.jsonl"
    before = store.read_bytes()
    extra = folder / "catalogue" / "receipt.json"
    extra.parent.mkdir()
    extra.write_text('{"edition":"Catalogue entry"}')
    assert main(args) != 0
    assert store.read_bytes() == before
