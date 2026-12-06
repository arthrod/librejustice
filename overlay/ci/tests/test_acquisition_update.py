import gzip
import hashlib
import json
import sqlite3
import signal
import subprocess
import sys
import zlib

import pytest

from overlay.ingest import update


def municipal(tmp_path, doc, status, body):
    root = tmp_path / "city"
    (root / "acquisition").mkdir(parents=True)
    inventory = root / "inventory.jsonl"
    inventory.write_text(json.dumps(doc) + "\n")
    with sqlite3.connect(root / "acquisition/state.sqlite") as db:
        db.executescript("CREATE TABLE snapshot(digest TEXT); CREATE TABLE acts(id TEXT,item TEXT,status TEXT,body BLOB,error TEXT)")
        db.execute("INSERT INTO snapshot VALUES(?)", (hashlib.sha256(inventory.read_bytes()).hexdigest(),))
        db.execute("INSERT INTO acts VALUES(?,?,?,?,?)", (doc["id"], json.dumps(doc), status, body, None))
    return root


def test_municipal_checkpoint_keeps_pending_metadata_and_rejects_wrong_inventory(tmp_path):
    doc = {"id": "law", "availability": "metadata_only"}
    root = municipal(tmp_path, doc, "pending", None)
    emitted = list(update.municipal_rows(root))
    assert emitted == [dict(doc, acquisition_status="pending")]
    (root / "inventory.jsonl").write_text("{}\n")
    with pytest.raises(ValueError, match="digest"):
        list(update.municipal_rows(root))


def test_municipal_checkpoint_rejects_wrong_completed_identity(tmp_path):
    root = municipal(tmp_path, {"id": "law"}, "full_text", zlib.compress(b'{"id":"other"}'))
    with pytest.raises(ValueError, match="identity"):
        list(update.municipal_rows(root))


def test_facsimile_needs_matching_publisher_bytes(tmp_path):
    import gzip
    raw = b"%PDF-original"
    url = "https://www.saopaulo.sp.leg.br/file.pdf"
    catalogue = "https://www.saopaulo.sp.leg.br/catalogue"
    def cache(url, data):
        key = hashlib.sha256(url.encode()).hexdigest()
        path = tmp_path / "captures" / key[:2] / (key + ".gz")
        path.parent.mkdir(parents=True)
        path.write_bytes(gzip.compress(data))
        return path
    compressed = cache(url, raw)
    cache(catalogue, b"catalogue")
    receipt = {"id": "law", "media_type": "application/pdf", "pages": 1,
               "source_url": url, "catalogue_url": catalogue,
               "catalogue_sha256": hashlib.sha256(b"catalogue").hexdigest(),
               "sha256": hashlib.sha256(raw).hexdigest(),
               "capture_path": str(compressed.relative_to(tmp_path))}
    update.verify_facsimile(tmp_path, receipt, "law")
    heading = {k: v for k, v in receipt.items() if not k.startswith("catalogue")}
    update.verify_facsimile(tmp_path, dict(heading, identity_method="official_pdf_heading"), "law")
    with pytest.raises(ValueError, match="identity evidence"):
        update.verify_facsimile(tmp_path, heading, "law")
    compressed.write_bytes(gzip.compress(b"different"))
    with pytest.raises(ValueError, match="digest"):
        update.verify_facsimile(tmp_path, receipt, "law")


def test_incomplete_snapshot_retains_prior_complete_pointer_and_census(tmp_path, monkeypatch):
    from overlay.ci import full_content

    frozen = tmp_path / "frozen"
    frozen.mkdir()
    xml = b"<normas><norma><idNorma>12</idNorma><idTipo>9</idTipo><data>2000-01-01</data><numero>1</numero></norma></normas>"
    (frozen / "normas.xml.gz").write_bytes(gzip.compress(xml))
    (frozen / "summary.json").write_text(json.dumps({"inventory_count": 1, "sha256": hashlib.sha256(xml).hexdigest()}))
    monkeypatch.setattr(full_content, "STATE_INVENTORY", frozen)
    manifests = tmp_path / "manifests"
    manifests.mkdir()
    monkeypatch.setattr(update, "MANIFESTS", manifests)
    census = tmp_path / "baseline"
    accepted = tmp_path / "accepted"
    for directory in (census, accepted):
        (directory / "reports").mkdir(parents=True)
    for source in update.SOURCES:
        (manifests / f"{source}.yaml").write_text("core_set: []\n")
        doc = dict(id=f"urn:{source}", source_id=source, availability="full_text", text="Art. 1º",
                   source_url="https://example.org/law", capture={"role": "original_text", "sha256": "a" * 64})
        if source == "sp_estadual":
            doc.update(id_norma="12", id="urn:lex:br;sao.paulo:estadual:lei:2000-01-01;1")
        report = dict(source_id=source, status="ok", inventory_count=1)
        for directory in (census, accepted):
            (directory / f"{source}.jsonl").write_text(json.dumps(doc) + "\n")
            if source in {"federal", "cvm"}:
                receipts = directory / "reports" / f"{source}-annexes.jsonl"
                receipts.write_text(json.dumps(dict(id=doc["id"], publication_sha256="a"*64,
                                                      status="complete", assets=[], gaps=[])) + "\n")
                report["annex_inventory"] = dict(receipts=receipts.name, sha256=update.digest(receipts),
                                                  inspected=1, complete_acts=1, unresolved_acts=0)
            (directory / "reports" / f"{source}.json").write_text(json.dumps(report))
    root = tmp_path / "output"
    args = ["snapshot", "--root", str(root), "--baseline", str(census), "--accepted", str(accepted),
            "--city", str(tmp_path / "city"), "--state", str(tmp_path / "state")]
    assert update.main(args) == 0
    original = (root / "complete").resolve()
    # Kill the real publisher after it creates the new link, before the rename.
    child = """
import os, signal, sys
from pathlib import Path
from overlay.ci import full_content
from overlay.ingest import update
full_content.STATE_INVENTORY = Path(sys.argv[1])
update.MANIFESTS = Path(sys.argv[2])
replace = os.replace
def stop_at_switch(src, dst):
    if dst.parent.name == 'serving' and dst.name == 'federal.jsonl':
        os.kill(os.getpid(), signal.SIGKILL)
    replace(src, dst)
os.replace = stop_at_switch
sys.exit(update.main(sys.argv[3:]))
"""
    killed = subprocess.run([sys.executable, "-c", child, str(frozen), str(manifests), *args])
    assert killed.returncode == -signal.SIGKILL
    assert (root / "serving/federal.jsonl").resolve(strict=True) == original / "federal.jsonl"
    municipal = accepted / "sp_municipal.jsonl"
    doc = json.loads(municipal.read_text())
    doc.update(availability="metadata_only", text="summary")
    municipal.write_text(json.dumps(doc) + "\n")
    assert update.main(args) == 1
    assert (root / "complete").resolve() == original
    latest = (root / "latest").resolve()
    serving = root / "serving"
    assert (serving / "sp_municipal.jsonl").resolve(strict=True) == original / "sp_municipal.jsonl"
    assert (serving / "federal.jsonl").resolve(strict=True) == latest / "federal.jsonl"
    municipal.write_text("{malformed")
    assert update.main(args) == 1
    assert (serving / "sp_municipal.jsonl").resolve(strict=True) == original / "sp_municipal.jsonl"
    assert (serving / "cvm.jsonl").resolve(strict=True).parent != latest
    assert latest != original
    assert {p.stem for p in latest.glob("*.jsonl")} == set(update.SOURCES)
    assert (latest / "reports/gaps.jsonl").is_file()
    assert json.loads((latest / "sp_municipal.jsonl").read_text())["id"] == doc["id"]
    report = json.loads((latest / "reports/sp_municipal.json").read_text())
    assert report["inventory_count"] == 1 and report["full_text"] == 0
    assert report["metadata_only"] == 1 and report["snapshot_sha256"] == update.digest(latest / "sp_municipal.jsonl")


def test_scanned_city_act_requires_both_original_publisher_indexes(tmp_path):
    import gzip
    from overlay.ingest.parsers.sp_municipal.full_text import prefeitura_urls

    doc = dict(id="law", source_url="https://legislacao.prefeitura.sp.gov.br/leis/lei-1",
               capture={"media_type": "application/pdf", "sha256": hashlib.sha256(b"original act").hexdigest()})
    root = municipal(tmp_path, doc, "full_text", zlib.compress(json.dumps(doc).encode()))
    original_key = hashlib.sha256(doc["source_url"].encode()).hexdigest()
    original = root / "acquisition/captures" / original_key[:2] / (original_key + ".gz")
    original.parent.mkdir(parents=True, exist_ok=True)
    original.write_bytes(gzip.compress(b"original act"))
    urls = prefeitura_urls(doc)
    index_key = hashlib.sha256(urls[0].encode()).hexdigest()
    capture = root / "acquisition/captures" / index_key[:2] / (index_key + ".gz")
    capture.parent.mkdir(parents=True)
    capture.write_bytes(gzip.compress(b"publisher index"))
    key = hashlib.sha256(doc["id"].encode()).hexdigest()
    path = root / "acquisition/attachments" / key[:2] / (key + ".json")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(dict(id=doc["id"], source_sha256=doc["capture"]["sha256"], failures=[], attachments=[],
                                    publisher_indexes=[dict(source_url=urls[0], sha256=hashlib.sha256(b"publisher index").hexdigest())])))
    row, = update.municipal_rows(root)
    assert row["annex_receipt"]["missing_publisher_indexes"] == [urls[1]]
    capture.write_bytes(gzip.compress(b"different source"))
    with pytest.raises(ValueError, match="digest mismatch"):
        list(update.municipal_rows(root))


def test_snapshot_accepts_frozen_city_ledger(tmp_path):
    doc = {"id": "law", "availability": "metadata_only"}
    root = municipal(tmp_path, doc, "pending", None)
    frozen = tmp_path / "producer-backup.sqlite"
    live = root / "acquisition/state.sqlite"
    with sqlite3.connect(live) as source, sqlite3.connect(frozen) as copy:
        source.backup(copy)
        source.execute("UPDATE acts SET status='failed'")
    assert list(update.municipal_rows(root, ledger=frozen))[0]["acquisition_status"] == "pending"
    assert list(update.municipal_rows(root))[0]["acquisition_status"] == "failed"


def test_state_selection_uses_current_publication_and_checks_its_bytes(tmp_path):
    from types import SimpleNamespace

    folder = tmp_path / "state/current"
    folder.mkdir(parents=True)
    current = folder / "sp_estadual.jsonl"
    current.write_text('{"id":"new"}\n')
    (folder / "coverage.json").write_text(json.dumps({"output_sha256": update.digest(current)}))
    prior = tmp_path / "latest/reports"
    prior.mkdir(parents=True)
    (prior / "sp_estadual.json").write_text('{"baseline_sha256":"unrelated"}')
    args = SimpleNamespace(state=folder.parent, state_ledger=None, root=tmp_path)
    records, origin = update.source_rows(args, "sp_estadual", None)
    assert list(records) == [{"id":"new"}]
    assert origin == str(current)
    current.write_text('{"id":"changed"}\n')
    records, _ = update.source_rows(args, "sp_estadual", None)
    with pytest.raises(ValueError, match="digest"):
        list(records)


@pytest.mark.parametrize("changed", ["primary", "status", "lookup", "conflict", "identity", "original", "catalogue", "city", "alternate"])
def test_combined_municipal_reader_verifies_all_completed_document_sources(tmp_path, changed):
    import gzip

    roles = ("primary", "status", "lookup", "conflict", "identity", "original", "catalogue", "city", "alternate")
    links = {role: {"source_url": f"https://publisher.example/{role}",
                    "sha256": hashlib.sha256(role.encode()).hexdigest()} for role in roles}
    doc = {"id": "law", "source_url": links["primary"]["source_url"], "capture": links["primary"],
           "status_evidence": links["status"], "status_lookup": links["lookup"],
           "publisher_identity": links["identity"], "conflicting_status_evidence": links["conflict"],
           "original_facsimile": {**links["original"], "catalogue_url": links["catalogue"]["source_url"],
                                  "catalogue_sha256": links["catalogue"]["sha256"],
                                  "prefeitura_url": links["city"]["source_url"], "prefeitura_sha256": links["city"]["sha256"],
                                  "alternate_originals": [links["alternate"]]}}
    root = municipal(tmp_path, doc, "full_text", zlib.compress(json.dumps(doc).encode()))
    paths = {}
    for role, link in links.items():
        key = hashlib.sha256(link["source_url"].encode()).hexdigest()
        path = root / "acquisition/captures" / key[:2] / (key + ".gz")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(role.encode()))
        paths[role] = path
    assert list(update.municipal_rows(root, include_receipts=False)) == [doc]
    paths[changed].write_bytes(gzip.compress(b"changed"))
    with pytest.raises(ValueError, match="digest changed"):
        list(update.municipal_rows(root, include_receipts=False))


def test_municipal_gazette_leaves_are_verified_before_publication(tmp_path):
    import gzip
    raw = b"publisher HTML"
    url = "https://publisher.example/law"
    digest = hashlib.sha256(raw).hexdigest()
    doc = {"id": "law", "source_url": url, "capture": {"media_type": "text/html", "sha256": digest}}
    root = municipal(tmp_path, doc, "full_text", zlib.compress(json.dumps(doc).encode()))
    def cache(source_url, payload):
        key = hashlib.sha256(source_url.encode()).hexdigest()
        relative = f"captures/{key[:2]}/{key}.gz"
        path = root / "acquisition" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(payload))
        return relative
    cache(url, raw)
    page_url = "https://www.imprensaoficial.com.br/DO/GatewayPDF.aspx?link=page.pdf"
    leaf = b"%PDF-leaf"
    path = cache(page_url, leaf)
    receipt_key = hashlib.sha256(b"law").hexdigest()
    receipt = root / "acquisition/attachments" / receipt_key[:2] / (receipt_key + ".json")
    receipt.parent.mkdir(parents=True)
    page = {"source_url": page_url, "sha256": hashlib.sha256(leaf).hexdigest(),
            "capture_path": path, "media_type": "application/pdf"}
    receipt.write_text(json.dumps({"id": "law", "source_sha256": digest, "attachments": [], "gazette_pages": [page]}))
    assert list(update.municipal_rows(root))[0]["annex_receipt"]["gazette_pages"] == [page]
    cache(page_url, b"changed")
    with pytest.raises(ValueError, match="digest mismatch"):
        list(update.municipal_rows(root))


def test_multipart_municipal_gazette_rejects_missing_or_corrupted_middle_page(tmp_path):
    import gzip
    from overlay.ingest.parsers.sp_municipal.integrity import verify_document_sources
    leaves = []
    for number in [64, 65, 66]:
        data = f"newspaper page {number}".encode()
        url = f"https://publisher.example/page{number}.pdf"
        key = hashlib.sha256(url.encode()).hexdigest()
        path = tmp_path / "captures" / key[:2] / (key + ".gz")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(data))
        leaves.append({"page": number, "source_url": url, "sha256": hashlib.sha256(data).hexdigest()})
    doc = {"id": "budget", "source_url": leaves[0]["source_url"], "capture": {"sha256": leaves[0]["sha256"]},
           "capture_scope": "first_gazette_page", "transcription": {"pages": 3}, "gazette_pages": leaves}
    verify_document_sources(tmp_path, doc)
    with pytest.raises(ValueError, match="Incomplete"):
        verify_document_sources(tmp_path, {**doc, "gazette_pages": [leaves[0], leaves[2]]})
    digest = hashlib.sha256(leaves[1]["source_url"].encode()).hexdigest()
    (tmp_path / "captures" / digest[:2] / (digest + ".gz")).write_bytes(gzip.compress(b"corrupted"))
    with pytest.raises(ValueError, match="digest"):
        verify_document_sources(tmp_path, doc)
