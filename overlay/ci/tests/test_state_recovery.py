import json

import pytest

from overlay.ci import state_recovery as replay


def test_candidate_is_byte_preserving_and_exclusive(tmp_path):
    old = tmp_path / "old"
    old.write_bytes(b'{ "id_norma" : "11" }\n{"id_norma":"12"}\n')
    new = tmp_path / "new"
    verified = replay.write_candidate(old, new, {"12": {"id_norma": "12", "text": "São Paulo"}})
    lines = new.read_bytes().splitlines(keepends=True)
    assert lines[0] == old.read_bytes().splitlines(keepends=True)[0]
    assert json.loads(lines[1])["text"] == "São Paulo"
    assert set(verified) == {"12"}
    with pytest.raises(FileExistsError):
        replay.write_candidate(old, new, {})


def test_source_directories_and_symlink_aliases_are_protected(tmp_path):
    store = tmp_path / "store"
    store.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(store, target_is_directory=True)
    with pytest.raises(ValueError):
        replay.new_output(alias / "new", [store])
    assert not (store / "new").exists()


def test_only_body_receipts_are_prospects():
    base = {"id_norma": "12", "availability": "metadata_only", "source_url": "catalog",
            "capture": {"role": "inventory", "sha256": "a" * 64},
            "official_body_capture": {"url": "act", "sha256": "b" * 64}}
    [claim] = replay.prospects("jsonl", "12", base)
    assert claim["source_url"] == "act"
    assert claim["capture"]["sha256"] == "b" * 64
    assert list(replay.prospects("acquisition", "12", {"state": "pending"})) == []


def test_rebuild_requires_review_and_source_bytes_and_preserves_other_rows(tmp_path, monkeypatch):
    import gzip
    import hashlib
    import socket

    from overlay.ingest.parsers.sp_estadual.alesp import parse_alesp_normas_xml
    from overlay.ingest.parsers.sp_estadual.freeze import summarize
    from overlay.ingest.parsers.sp_estadual.normalize import normalize

    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("network access during replay"))
    state, unified, inventory = (tmp_path / d for d in ("state", "unified", "xml"))
    for directory in (state, unified, inventory):
        directory.mkdir()
    xml = ("<normas fetched_at='2020-02-02T00:00:00Z'>" + "".join(
        f"<norma><idNorma>{i}</idNorma><idTipo>9</idTipo><numero>{i}</numero>"
        f"<data>2020-02-01</data><ementa>Serviços públicos.</ementa>"
        f"<urlFicha>https://www.al.sp.gov.br/norma/{i}</urlFicha></norma>" for i in range(1, 5)
    ) + "</normas>").encode()
    (inventory / "normas.xml.gz").write_bytes(gzip.compress(xml))
    summary = summarize(xml)
    (inventory / "summary.json").write_text(json.dumps(summary))
    originals = list(parse_alesp_normas_xml(xml, {}, inventory_only=True).documents)
    reviews = []
    listing = []
    for row in originals:
        key = row["id_norma"]
        url = f"https://www.al.sp.gov.br/repositorio/legislacao/lei/2020/lei-{key}-01.02.2020.html"
        listing.append(dict(idNorma=key, nuNorma=key, urlIntegraListaPesquisa=url))
        body = (f"<html><body><h1>LEI Nº {key}, DE 1 DE FEVEREIRO DE 2020</h1>"
                f"<p>Artigo 1º - Fica autorizada a abertura de escolas neste município.</p></body></html>").encode()
        digest = hashlib.sha256(body).hexdigest()
        stamp = "2020-02-02T12:00:00Z"
        row["official_body_capture"] = dict(url=url, sha256=digest, retrieved_at=stamp, media_type="text/html")
        fresh = normalize(row, body, url, digest, stamp)
        if key != "2":  # An otherwise valid capture without independent review.
            reviews.append(dict(id_norma=key, url=url, sha256=digest, scope="original_text",
                                text_sha256=hashlib.sha256(fresh["text"].encode()).hexdigest()))
        if key != "3":  # A review cannot substitute for a missing blob.
            path = state / "blobs" / digest[:2] / (digest + ".gz")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gzip.compress(body))
        if key == "4":  # Already full; keep the entire prior record, even its formatting.
            row.update(fresh)
    (state / "listing").mkdir()
    (state / "listing/0000.json.gz").write_bytes(gzip.compress(json.dumps({"content": listing}).encode()))
    for review in reviews:
        review.update(catalog_page="listing/0000.json.gz", catalog_sha256=hashlib.sha256(
            json.dumps({"content": listing}).encode()).hexdigest())
    (inventory / "recovery-572-reviewed.json").write_text(json.dumps(
        dict(inventory_sha256=summary["sha256"], captures=reviews)))
    baseline = unified / "sp_estadual.jsonl"
    baseline.write_bytes(b"".join(json.dumps(r, ensure_ascii=False).encode() + b"\n" for r in originals))
    before = baseline.read_bytes()
    result = replay.build(state, unified, baseline, tmp_path / "out", inventory)
    assert result["verified_gain_ids"] == ["1"]
    assert result["candidate"]["tiers"]["A"]["full_text"] == 2
    assert result["outcomes"]["requires_completeness_review"] == 1
    assert result["outcomes"]["missing_capture_file"] == 1
    assert (tmp_path / "out/replaced-baseline-rows.jsonl").read_bytes() == before.splitlines(keepends=True)[0]
    accepted = json.loads((tmp_path / "out/sp_estadual.jsonl").read_bytes().splitlines()[0])
    assert "official_body_capture" not in accepted
    assert accepted["status_evidence"]["capture"] == originals[0]["capture"]
    assert baseline.read_bytes() == before
    assert (tmp_path / "out/sp_estadual.jsonl").read_bytes().splitlines()[1:] == before.splitlines()[1:]
