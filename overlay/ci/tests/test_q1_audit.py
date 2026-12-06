import hashlib
import json

import pytest

from overlay.ci.q1_audit import audit


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def archive(tmp_path):
    sample = tmp_path / "sample.jsonl"
    rows = [
        dict(id_norma="1", tier="A", id_tipo="9", decade=1990,
             record={"source_url": "https://example.org/act.html", "availability": "full_text", "text": "Art. 1º\nTeste"}),
        dict(id_norma="2", tier="A", id_tipo="9", decade=1990,
             record={"availability": "metadata_only", "text": "Ementa"}),
    ]
    sample.write_text("".join(json.dumps(r) + "\n" for r in rows))
    ref = dict(url="https://example.org/act.html", http_status=200,
               retrieved_at="2026-12-06T05:00:00Z", sha256=digest(b"body"))
    for folder in ("receipts", "blobs", "texts"):
        (tmp_path / folder).mkdir()
    (tmp_path / "receipts/1.json").write_text(json.dumps(ref))
    (tmp_path / "blobs" / ref["sha256"]).write_bytes(b"body")
    (tmp_path / "texts/1.txt").write_text("Art. 1º Teste")
    results = [{k: v for k, v in r.items() if k != "record"} for r in rows]
    results[0].update(status="match", reason="normalized_text_equal", frozen_text_present=True,
                      capture=ref, url=ref["url"], fresh_normalized_sha256=digest("Art. 1º Teste".encode()))
    results[1].update(status="missing_fresh_text", reason="unattempted", frozen_text_present=False)
    (tmp_path / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in results))
    return tmp_path, sample


def test_independent_counts_expose_complete_denominator(archive):
    report = audit(*archive)
    assert report["tiers"]["A"]["selected"] == 2
    assert report["tiers"]["A"]["compared"] == 1
    assert report["tiers"]["A"]["mismatch_fraction_of_compared"] == 0
    assert report["strata"][0]["gaps"] == {"unattempted": 1}


@pytest.mark.parametrize("tamper", ["body", "text", "duplicate", "stratum", "relabel", "receipt"])
def test_refuses_unsubstantiated_or_unaligned_results(archive, tamper):
    root, sample = archive
    path = root / "results.jsonl"
    data = [json.loads(line) for line in path.read_text().splitlines()]
    if tamper == "body":
        next((root / "blobs").iterdir()).write_bytes(b"wrong")
    elif tamper == "text":
        (root / "texts/1.txt").write_text("wrong")
    elif tamper == "duplicate":
        data.append(data[0])
    elif tamper == "stratum":
        data[0]["tier"] = "B"
    elif tamper == "receipt":
        (root / "receipts/1.json").write_text("{}")
    else:
        data[0]["status"] = "mismatch"
    path.write_text("".join(json.dumps(r) + "\n" for r in data))
    with pytest.raises(ValueError):
        audit(root, sample)


def test_actual_mismatch_requires_an_accurate_triage_statement(archive):
    root, sample = archive
    path = root / "results.jsonl"
    first, second = map(json.loads, path.read_text().splitlines())
    fresh = "Art. 1º Diferente"
    (root / "texts/1.txt").write_text(fresh)
    first.update(status="mismatch", reason="different_capture_and_text",
                 fresh_normalized_sha256=digest(fresh.encode()),
                 triage={"first_different_character": 8,
                         "frozen_context": "Art. 1º Teste", "fresh_context": fresh})
    path.write_text(json.dumps(first) + "\n" + json.dumps(second))
    assert audit(root, sample)["total"]["mismatch_fraction_of_compared"] == 1
    first["triage"]["first_different_character"] = 9
    path.write_text(json.dumps(first) + "\n" + json.dumps(second))
    with pytest.raises(ValueError, match="mismatch triage"):
        audit(root, sample)
