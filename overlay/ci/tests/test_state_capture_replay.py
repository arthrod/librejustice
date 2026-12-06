import gzip
import hashlib
import json

import pytest

from overlay.ci.state_capture_replay import CaptureVerifier


URL = "https://www.al.sp.gov.br/repositorio/legislacao/lei/2020/lei-1-01.02.2020.html"
BASE = dict(id="urn:jl:sp_estadual:lei:2020-02-01;1", id_norma="42", number="1", doc_type="lei",
            date="2020-02-01", status="unknown", text="Autoriza a despesa.", title="Lei 1",
            availability="metadata_only")
BODY = ("<html><body><a href='/norma/42'>Ficha informativa</a>"
        "<h1>LEI Nº 1, DE 1 DE FEVEREIRO DE 2020</h1>"
        "<p>Artigo 1º - Fica autorizada a despesa pública para o atendimento de saúde.</p>"
        "</body></html>").encode()


def claim(root, raw=BODY):
    sha = hashlib.sha256(raw).hexdigest()
    path = root / "blobs" / sha[:2] / (sha + ".gz")
    path.parent.mkdir(parents=True)
    path.write_bytes(gzip.compress(raw))
    listing = root / "listing"
    listing.mkdir()
    record = dict(idNorma="42", tipo="Lei", nuNorma="1", data="01/02/2020", urlIntegraListaPesquisa=URL)
    (listing / "0000.json.gz").write_bytes(gzip.compress(json.dumps({"content": [record]}).encode()))
    return {**BASE, "source_url": URL, "text": "invented edition text",
            "capture": {"sha256": sha, "retrieved_at": "2026-12-03T01:01:01+00:00", "media_type": "text/html"}}


def test_reconstructs_text_from_captured_bytes(tmp_path):
    with CaptureVerifier(tmp_path) as verifier:
        row = verifier.replay(BASE, claim(tmp_path))
    assert "despesa pública" in row["text"]
    assert "invented" not in row["text"]


@pytest.mark.parametrize(("change", "reason"), [
    ("wrong_url", "unverified_source_url"), ("wrong_id", "edition_identity_conflict"),
    ("wrong_bytes", "source_digest_mismatch"), ("missing_blob", "missing_capture_file"),
    ("wrong_ficha", "identity"), ("truncated", "completeness"),
    ("missing_annex", "linked_content_requires_extraction"),
    ("wrong_kind", "identity"), ("wrong_mime", "capture_media_mismatch"),
])
def test_refuses_unverified_gain(tmp_path, change, reason):
    raw = BODY
    if change == "wrong_ficha":
        raw = raw.replace(b"/norma/42", b"/norma/24")
    if change == "wrong_kind":
        raw = raw.replace(b"<h1>LEI", b"<h1>DECRETO")
    if change == "truncated":
        raw = raw.split(b"</body>")[0]
    if change == "missing_annex":
        raw = raw.replace(b"</body>", b"<img src='anexo.png'></body>")
    row = claim(tmp_path, raw)
    if change == "wrong_url":
        row["source_url"] = URL.replace("lei-1-", "lei-2-")
    if change == "wrong_id":
        row["id_norma"] = "24"
    if change == "wrong_mime":
        row["capture"]["media_type"] = "application/pdf"
    blob = next((tmp_path / "blobs").glob("*/*.gz"))
    if change == "wrong_bytes":
        blob.write_bytes(gzip.compress(BODY + b" "))
    if change == "missing_blob":
        blob.unlink()
    with CaptureVerifier(tmp_path) as verifier, pytest.raises(ValueError, match=reason):
        verifier.replay(BASE, row)


def test_repeal_notice_with_operative_looking_abstract_is_not_the_law(tmp_path):
    raw = BODY.replace("Artigo 1º -".encode(), b"").replace(b"</p>", b"</p><p>Revogada pela Lei 2.</p>")
    with CaptureVerifier(tmp_path) as verifier, pytest.raises(ValueError, match="no_verified_operative_provision"):
        verifier.replay(BASE, claim(tmp_path, raw))


def test_provincial_orthography_without_modern_dash(tmp_path):
    raw = BODY.replace("Artigo 1º -".encode(), "Art. 1.º".encode())
    with CaptureVerifier(tmp_path) as verifier:
        row = verifier.replay(BASE, claim(tmp_path, raw))
    assert "Fica autorizada" in row["text"]


def test_replays_ordered_annexes_from_verified_bytes(tmp_path):
    from overlay.ingest.parsers.sp_estadual.assets import asset_path

    row = claim(tmp_path, BODY.replace(b"</body>", b"<a href='anexo.csv'>Anexo</a></body>"))
    url = URL.rsplit("/", 1)[0] + "/anexo.csv"
    payload = "Grupo;Valor\nA;12".encode()
    path = tmp_path / asset_path(url)
    path.parent.mkdir(parents=True)
    path.write_bytes(gzip.compress(payload))
    row["attachment_captures"] = [{
        "url": url, "media_type": "text/csv", "sha256": hashlib.sha256(payload).hexdigest(),
        "status": "awaiting_transcription", "retrieved_at": row["capture"]["retrieved_at"],
    }]
    with CaptureVerifier(tmp_path) as verifier:
        parsed = verifier.replay(BASE, row)
        assert parsed["text"].endswith("Grupo\tValor\nA\t12")
        row["attachment_captures"][0]["sha256"] = "0" * 64
        with pytest.raises(ValueError, match="source_digest_mismatch"):
            verifier.replay(BASE, row)


def test_bare_heading_does_not_identify_catalog_suffix(tmp_path):
    row = claim(tmp_path, BODY.replace(b"<a href='/norma/42'>Ficha informativa</a>", b""))
    listing = tmp_path / "listing/0000.json.gz"
    records = json.loads(gzip.decompress(listing.read_bytes()))
    records["content"][0]["dsComplementoNorma"] = "A"
    listing.write_bytes(gzip.compress(json.dumps(records).encode()))
    with CaptureVerifier(tmp_path) as verifier, pytest.raises(ValueError, match="identity"):
        verifier.replay(BASE, row)


def test_media_inference_only_for_binding_from_acquisition_ledger(tmp_path):
    row = claim(tmp_path)
    del row["capture"]["media_type"]
    with CaptureVerifier(tmp_path) as verifier:
        with pytest.raises(ValueError, match="capture_media_mismatch"):
            verifier.replay(BASE, row)
        assert verifier.replay(BASE, row, acquisition=True)["capture"]["media_type"] == "text/html"
        row["capture"]["media_type"] = "application/pdf"
        with pytest.raises(ValueError, match="capture_media_mismatch"):
            verifier.replay(BASE, row, acquisition=True)


def test_unclosed_deletion_during_link_discovery_rejects_only_this_capture(tmp_path):
    row = claim(tmp_path, BODY.replace(b"</body>", b"<del>texto</body>"))
    with CaptureVerifier(tmp_path) as verifier, pytest.raises(ValueError, match="unclosed deletion"):
        verifier.replay(BASE, row)


def test_reviewed_same_day_number_collision_recovers_only_presidente_wenceslau(tmp_path):
    from pathlib import Path

    overlay = Path(__file__).resolve().parents[2]
    review = next(r for r in json.loads((overlay / "inventories/sp_estadual/recovery-572-reviewed.json")
                                        .read_text())["captures"] if r["id_norma"] == "71564")
    base = {**BASE, "id_norma": "71564", "id": "urn:jl:sp_estadual:lei:1925-12-12;71564",
            "number": "2083", "date": "1925-12-12", "text": "Cria o distrito de paz de Presidente Wenceslau."}
    compressed = (overlay / "fixtures/raw/sp_estadual/s3/lei-2083A.html.gz").read_bytes()
    blob = tmp_path / "blobs" / review["sha256"][:2] / (review["sha256"] + ".gz")
    blob.parent.mkdir(parents=True)
    blob.write_bytes(compressed)
    listing = tmp_path / "listing"
    listing.mkdir()
    record = dict(idNorma="71564", nuNorma="2083", dsComplementoNorma="A", urlIntegraListaPesquisa=review["url"])
    (listing / "0171.json.gz").write_bytes(gzip.compress(json.dumps({"content": [record]}).encode()))
    claim = dict(id_norma="71564", source_url=review["url"], capture=dict(
        sha256=review["sha256"], media_type="text/html", retrieved_at="2026-12-04T01:00:00Z"))
    with CaptureVerifier(tmp_path) as verifier:
        result = verifier.replay(base, claim)
        assert hashlib.sha256(result["text"].encode()).hexdigest() == review["text_sha256"]
        assert len(result["articles"]) == 3
        with pytest.raises(ValueError, match="identity"):
            verifier.replay({**base, "text": "Concessão à Companhia Brasital."}, claim)
