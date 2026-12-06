from hashlib import sha256
import json

import pytest

from overlay.ingest.parsers.sapl import ac_progress
from overlay.ingest.parsers.sapl.ac_queue import draw
from overlay.ingest.parsers.sapl.acquire_ac import source_url
from overlay.ingest.parsers.sapl.inventory import save


def test_progress_reconciles_missing_file_and_pending_ids_offline(tmp_path):
    queue, binding = draw()
    (tmp_path / "queue.json").write_bytes(queue)
    save(tmp_path / "draw.json", binding)
    row = json.loads(queue)[0]["row"]
    url = source_url(row)
    data = b"unavailable"
    digest = sha256(data).hexdigest()
    (tmp_path / "blobs").mkdir()
    (tmp_path / "blobs" / digest).write_bytes(data)
    response = dict(url=url, bytes=len(data), sha256=digest, http_status=404)
    save(tmp_path / "responses" / (sha256(url.encode()).hexdigest() + ".json"), response)
    receipt = tmp_path / "receipts" / f"{row['id']}.json"
    save(receipt, dict(response, id=row["id"], status="not_found"))

    report = ac_progress.progress(tmp_path)
    assert report["buckets"] == {"failed": 1, "metadata_only": 2365, "full_text": 0}
    assert report["acquisition"] == {"pending": 2365, "not_found": 1}

    save(receipt, dict(response, id=row["id"], status="captured"))
    with pytest.raises(ValueError, match="status mismatch"):
        ac_progress.progress(tmp_path)


@pytest.mark.parametrize("has_publication", [True, False])
def test_normal_parser_replays_bound_acquisition_read_only(tmp_path, monkeypatch, has_publication):
    from overlay.ingest.parsers.sapl.ac_queue import FREEZE
    from overlay.ingest.parsers.sapl.parser import parse_snapshot

    for path in FREEZE.iterdir():
        (tmp_path / path.name).symlink_to(path)
    root = tmp_path / "acquisition"
    root.mkdir()
    queue, binding = draw()
    (root / "queue.json").write_bytes(queue)
    save(root / "draw.json", binding)
    row = next(item["row"] for item in json.loads(queue)
               if item["row"].get("texto_integral") and item["row"].get("data")
               and bool(item["row"].get("data_publicacao")) == has_publication)
    url = source_url(row)
    data = b"captured original"
    digest = sha256(data).hexdigest()
    (root / "blobs").mkdir()
    (root / "blobs" / digest).write_bytes(data)
    response = dict(url=url, bytes=len(data), sha256=digest, http_status=200,
                    fetched_at="2026-12-06T12:00:00Z")
    save(root / "responses" / (sha256(url.encode()).hexdigest() + ".json"), response)
    save(root / "receipts" / f"{row['id']}.json",
         dict(response, id=row["id"], status="captured"))
    original_text = ("LEI Nº 123, DE 1 DE MARÇO DE 2000\n"
                     "Art. 1º Fica instituído o programa estadual.\n"
                     "Parágrafo único. A União poderá aderir.\n"
                     "Art. 2º Esta Lei entra em vigor na data da publicação.\n"
                     "Rio Branco, 1 de março de 2000.")
    monkeypatch.setattr(ac_progress, "classify", lambda row, raw: dict(
        sha256=digest, kind="pdf", bucket="full_text", text=original_text,
        evidence={"article_lines": [1, 3, 4]}, reason="verified_original_text",
    ))

    manifest = dict(source_id="ac_estadual", jurisdiction="br.ac.estadual",
                    licence_note="Unverified", schema_version="1.1.0")
    for include_acquisition, expected in [(False, "metadata_only"), (True, "full_text")]:
        result, evidence = parse_snapshot(tmp_path, manifest, include_acquisition=include_acquisition)
        assert ("acquisition" in evidence) == include_acquisition
        document = next(doc for doc in result.documents
                        if doc["id"] == f"urn:jl:ac_estadual:sapl:{row['id']}")
        assert document["availability"] == expected
    assert document["capture"]["sha256"] == digest
    assert document["capture"]["retrieved_at"] == response["fetched_at"]
    assert document["source_url"] == url
    assert document["text"] == original_text
    assert [(article["number"], article["text"]) for article in document["articles"]] == [
        ("1", "Art. 1º Fica instituído o programa estadual.\nParágrafo único. A União poderá aderir."),
        ("2", "Art. 2º Esta Lei entra em vigor na data da publicação."),
    ]
    assert all(article["history"] == "unavailable" for article in document["articles"])
    assert document["status"] == "unknown"
    if has_publication:
        assert document["commencement_date"] == document["publication_date"] == row["data_publicacao"]
        assert document["publication_source"] == document["inventory_page"]["url"]
    else:
        assert "commencement_date" not in document
    assert not (root / "progress.json").exists()

    (root / "blobs" / digest).write_bytes(b"tampered original")
    with pytest.raises(ValueError, match="capture bytes mismatch"):
        parse_snapshot(tmp_path, manifest)
