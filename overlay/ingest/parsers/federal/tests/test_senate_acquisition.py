from overlay.ingest.parsers.federal.senate_acquisition import acquire


def test_missing_detail_retains_metadata():
    row = {"senate_id": "1", "tier": "C", "ementa": "Art. 1º Ementa"}
    result = acquire(row, None, [])
    assert result["bucket"] == "metadata_only"
    assert result["versions"] == []


def test_scan_link_without_reviewed_ocr_stays_metadata():
    row = {"senate_id": "2", "tier": "C"}
    evidence = {"publications": [{"tipo": "PUB", "urlPubOficial": "https://pesquisa.in.gov.br/page"}],
                "vides": []}
    result = acquire(row, evidence, [])
    assert result["facsimiles"] == ["https://pesquisa.in.gov.br/page"]
    assert result["bucket"] == "metadata_only"


def test_real_sample_reconciles_to_f1_and_preserves_versions(tmp_path):
    import json
    from overlay.ingest.parsers.federal.senate_acquisition import DATA, replay

    report = replay(tmp_path, [])
    assert report == json.loads((DATA / "acquisition-summary.json").read_bytes())
    assert report["acts"] == sum(sum(t.values()) for t in report["tiers"].values()) == 15076
    records = [json.loads(line) for line in (tmp_path / "acts.jsonl").read_bytes().splitlines()]
    assert len({r["senate_id"] for r in records}) == len(records)
    bodies = {r["number"]: r["versions"] for r in records if r["bucket"] == "full_text"}
    assert set(bodies) == {"8069", "8078", "13105"}
    for number, versions in bodies.items():
        last = {"8069": 267, "8078": 119, "13105": 1072}[number]
        for v in versions:
            assert set(map(str, range(1, last + 1))) <= {a["number"] for a in v["articles"]}
    assert {v["role"] for v in bodies["8078"]} == {"original", "compiled"}


def test_partial_republication_and_empty_body_do_not_count(tmp_path):
    row = {"senate_id": "2", "tier": "B"}
    pub = {"tipo": "PUB", "idBinario": "3"}
    path = tmp_path / "senado_pub_2_3.html"
    path.write_text("<html><body>Somente a ementa</body></html>")
    evidence = {"publications": [pub], "vides": []}
    assert acquire(row, evidence, [tmp_path])["bucket"] == "failed"
    pub["tipo"] = "RET"
    assert acquire(row, evidence, [tmp_path])["bucket"] == "metadata_only"


def test_completed_f1_generation_uses_its_own_detail(tmp_path):
    import json
    from overlay.ingest.parsers.federal.tests.test_senate_inventory import captures, freeze
    from overlay.ingest.parsers.federal.senate_acquisition import replay

    generation = tmp_path / "generation"
    output = tmp_path / "output"
    freeze(generation, 1990, 1990, fetch=captures().__getitem__)
    assert replay(output, [], generation)["acts"] == 1
    record = json.loads((output / "acts.jsonl").read_bytes())
    assert record["bucket"] == "full_text"
    assert record["detail_capture"]["url"].endswith("/549954")
