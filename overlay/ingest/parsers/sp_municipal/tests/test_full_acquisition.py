import hashlib
import json
from pathlib import Path

import pytest
import yaml

from overlay.ingest.parsers.sp_municipal import parser

DIR = Path(__file__).resolve().parents[1]
MANIFEST = yaml.safe_load((parser.REPO_ROOT / "overlay/manifests/sp_municipal.yaml").read_text())
ACT = parser.REPO_ROOT / "overlay/fixtures/raw/sp_municipal/lei13392_2002_consolidated.html"
SOURCE = "https://legislacao.prefeitura.sp.gov.br/leis/lei-13392-de-17-de-julho-de-2002"
ROW = {"source_id": "sp_municipal", "id": "urn:jl:sp_municipal:lei:2002-07-17;13392",
       "number": "13392", "date": "2002-07-17", "doc_type": "lei", "source_url": SOURCE}


def test_resume_snapshot_does_not_refetch_full_text(tmp_path):
    assert (DIR / "acquire.py").exists(), "missing resumable full-text acquisition"
    from overlay.ingest.parsers.sp_municipal.acquire import acquire
    inventory = tmp_path / "inventory.jsonl"
    inventory.write_text(json.dumps(ROW) + "\n")
    out = tmp_path / "full.jsonl"
    seen = []
    def fetch(url):
        seen.append(url)
        return ACT.read_bytes()
    args = dict(inventory=inventory, state=tmp_path / "state", output=out,
                manifest=MANIFEST, workers=1, fetch=fetch)
    first = acquire(**args)
    assert first["full_text"] == 1 and first["pending"] == first["failed"] == 0
    doc = json.loads(out.read_text())
    assert doc["id"] == ROW["id"]
    assert doc["capture"]["sha256"] == hashlib.sha256(ACT.read_bytes()).hexdigest()
    before = list(seen)
    assert acquire(**args) == first
    assert seen == before


def test_textless_wrapper_preserves_output_and_failure_reason(tmp_path):
    assert (DIR / "acquire.py").exists(), "missing full-text publication gate"
    from overlay.ingest.parsers.sp_municipal.acquire import acquire
    inv = tmp_path / "inventory.jsonl"
    inv.write_text(json.dumps(ROW) + "\n")
    out = tmp_path / "full.jsonl"
    out.write_text("previous corpus")
    report = acquire(inventory=inv, state=tmp_path / "state", output=out, manifest=MANIFEST,
                     workers=1, fetch=lambda _: b"<html><body>Sem texto</body></html>")
    assert report["failed"] == 1 and report["full_text"] == 0
    assert out.read_text() == "previous corpus"
    assert ROW["id"] in (tmp_path / "state/failures.jsonl").read_text()


def test_wrong_official_pdf_edition_is_rejected():
    assert (DIR / "full_text.py").exists(), "missing edition check"
    from overlay.ingest.parsers.sp_municipal.full_text import pdf_document
    text = "LEI Nº 13.392 DE 17 DE JULHO DE 2001\nArt. 1º Fica instituído o exemplo."
    with pytest.raises(ValueError, match="identity"):
        pdf_document(ROW, MANIFEST, [text], "https://www.saopaulo.sp.leg.br/iah/fulltext/leis/L13392.pdf", b"%PDF-")


def test_historical_decree_law_uses_official_number_from_catalogue_heading():
    from overlay.ingest.parsers.sp_municipal import full_text
    row = {**ROW, "id": "urn:jl:sp_municipal:decreto.lei:1939-09-14;gabinete-do-prefeito-1",
           "doc_type": "decreto.lei", "number": "gabinete-do-prefeito-1", "date": "1939-09-14",
           "title": "DECRETO LEI PREFEITO - PREF Nº 1 de 14 de Setembro de 1939"}
    assert hasattr(full_text, "archive_url")
    url = full_text.archive_url(row)
    assert url.endswith("/decretoslei/DLEI0001-1939.pdf")
    document = full_text.pdf_document(row, MANIFEST, [
        "DECRETO-LEI N.º 1 DE 14 DE SETEMBRO DE 1939\nArtigo 1.º Texto do decreto."
    ], url, b"%PDF-")
    assert document["id"] == row["id"] and document["number"] == "1"


def test_scan_watermark_alone_is_not_full_text():
    from overlay.ingest.parsers.sp_municipal.full_text import pdf_document
    good = "LEI Nº 13.392 DE 17 DE JULHO DE 2002\nArt. 1º Fica instituído o exemplo."
    watermark = "Câmara Municipal de São Paulo/SGP/Secretaria de Documentação/Disponibilizado pela Equipe"
    with pytest.raises(ValueError, match="page"):
        pdf_document(ROW, MANIFEST, [good, watermark], SOURCE, b"%PDF-")


def test_dated_original_catalogue_retains_full_facsimile_without_transcription(tmp_path):
    from io import BytesIO
    from pypdf import PdfWriter
    from overlay.ingest.parsers.sp_municipal import archive, full_text
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    buffer = BytesIO()
    writer.write(buffer)
    pdf = buffer.getvalue()
    url = full_text.archive_url(ROW)
    index = f'<td>LEI Nº 13.392&#160;17/07/2002 (<a href="{url}">texto original</a>)</td>'.encode()
    captures = full_text.Captures(tmp_path / "captures", lambda key: pdf if key == url else index)
    receipt = archive.prove(ROW, "13392", url, captures.read(url), captures)
    assert receipt["pages"] == 1
    assert receipt["sha256"] == hashlib.sha256(pdf).hexdigest()
    assert list((tmp_path / "facsimiles").rglob("*.json"))
    with pytest.raises(ValueError, match="confirm"):
        archive.prove({**ROW, "date": "2002-07-18"}, "13392", url, pdf, captures)


def test_changed_archived_original_blocks_atomic_publication(tmp_path):
    import gzip
    from overlay.ingest.parsers.sp_municipal.acquire import acquire
    inventory = tmp_path / "inventory.jsonl"
    inventory.write_text(json.dumps(ROW) + "\n")
    output = tmp_path / "full.jsonl"
    options = dict(inventory=inventory, state=tmp_path / "state", output=output,
                   manifest=MANIFEST, workers=1, fetch=lambda _: ACT.read_bytes())
    acquire(**options)
    output.write_text("prior publication")
    from overlay.ingest.parsers.sp_municipal.full_text import Captures, prefeitura_urls
    capture = Captures(tmp_path / "state/captures", lambda _: b"").path(prefeitura_urls(ROW)[0])
    capture.write_bytes(gzip.compress(b"other response"))
    with pytest.raises(ValueError, match="digest"):
        acquire(**options)
    assert output.read_text() == "prior publication"


def test_annex_receipt_hashes_bytes_and_reports_failed_assets(tmp_path):
    from overlay.ingest.parsers.sp_municipal import attachments, full_text
    html = b'<a href="/leis/test/anexo/map A.pdf">Mapa</a><a href="/leis/test/anexo/b.pdf">B</a>'
    pdf = b"%PDF-original-test"
    def fetch(url):
        if url == SOURCE:
            return html
        return pdf if "%20A" in url else b"<!doctype html>unavailable"
    captures = full_text.Captures(tmp_path / "captures", fetch)
    doc = {**ROW, "capture": {"sha256": hashlib.sha256(html).hexdigest()}}
    result = attachments.capture_act(doc, captures)
    [attachment] = result["attachments"]
    assert attachment["sha256"] == hashlib.sha256(pdf).hexdigest()
    assert attachment["media_type"] == "application/pdf"
    assert attachment["source_url"].endswith("/map%20A.pdf")
    assert result["failures"][0]["source_url"].endswith("/b.pdf")


def test_plano_diretor_download_index_distinguishes_original_maps_from_later_bills():
    from overlay.ingest.parsers.sp_municipal import attachments
    urls = attachments.files(b'<a href="/wp-content/uploads/2015/02/Mapa04_ZEIS1.pdf">PDF</a>'
                             b'<a href="/anexo_projeto_2023.pdf">PDF</a>',
                             attachments.PDE_INDEX, pde_index=True)
    assert list(urls) == ["https://gestaourbana.prefeitura.sp.gov.br/wp-content/uploads/2015/02/Mapa04_ZEIS1.pdf"]


def test_date_disagreement_needs_matching_independent_subject_and_pdf(tmp_path):
    from io import BytesIO
    from pypdf import PdfWriter
    from overlay.ingest.parsers.sp_municipal import archive, full_text
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    buffer = BytesIO()
    writer.write(buffer)
    pdf = buffer.getvalue()
    url = full_text.archive_url(ROW)
    record = (f'<td>LEI Nº 13.392 16/07/2002 (<a href="{url}">texto original</a>)</td>'
              '<td>Ementa:</td><td> </td><td>Dispõe sobre alienação de imóvel.</td>').encode()
    captures = full_text.Captures(tmp_path / "captures", lambda _: record)
    detail = b'<div class="bx-ementa">Correlacoes</div><div class="bx-ementa customStyle">DISPOE SOBRE ALIENACAO DE IMOVEL.</div>'
    receipt = archive.prove(ROW, "13392", url, pdf, captures, detail=(SOURCE, detail))
    assert receipt["camara_date"] == "2002-07-16"
    assert receipt["prefeitura_date"] == "2002-07-17"
    with pytest.raises(ValueError, match="confirm"):
        archive.prove(ROW, "13392", url, pdf, captures, detail=(SOURCE, detail.replace(b"IMOVEL", b"VEICULO")))
    generic = record.replace("Dispõe sobre alienação de imóvel.".encode(), b"Da outras providencias.")
    captures = full_text.Captures(tmp_path / "other", lambda _: generic)
    with pytest.raises(ValueError, match="confirm"):
        archive.prove(ROW, "13392", url, pdf, captures, detail=(SOURCE, detail.replace(
            b"DISPOE SOBRE ALIENACAO DE IMOVEL.", b"DA OUTRAS PROVIDENCIAS.")))


def test_rate_limit_honors_retry_after_and_keeps_first_success(tmp_path, monkeypatch):
    from email.message import Message
    from urllib.error import HTTPError
    from overlay.ingest.parsers.sp_municipal import full_text
    clock = [10.0]
    sleeps = []
    def advance(delay):
        sleeps.append(delay)
        clock[0] += delay
    monkeypatch.setattr(full_text.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(full_text.time, "sleep", advance)
    tries = []
    def fetch(url):
        tries.append(url)
        if len(tries) == 1:
            headers = Message()
            headers["Retry-After"] = "7"
            raise HTTPError(url, 429, "Too many requests", headers, None)
        return b"published"
    captures = full_text.Captures(tmp_path, fetch)
    assert captures.read(SOURCE) == captures.read(SOURCE) == b"published"
    assert sleeps == [7]
    assert tries == [SOURCE, SOURCE]


def test_single_unnumbered_article_preserves_published_designation():
    from overlay.ingest.parsers.sp_municipal.full_text import pdf_document
    text = "LEI Nº 13.392 DE 17 DE JULHO DE 2002\nArt. unico — Fica aberto um crédito especial."
    doc = pdf_document(ROW, MANIFEST, [text], SOURCE, b"%PDF-")
    assert [article["number"] for article in doc["articles"]] == ["único"]
    assert "Art. unico" in doc["text"]


def test_slow_scans_leave_a_worker_available_for_newer_texts(tmp_path, monkeypatch):
    from threading import Event
    from overlay.ingest.parsers.sp_municipal import acquire, full_text
    inventory = tmp_path / "inventory.jsonl"
    rows = [{**ROW, "number": str(i), "id": f"urn:jl:sp_municipal:lei:2002-07-17;{i}"} for i in range(1, 8)]
    inventory.write_text("".join(json.dumps(row) + "\n" for row in rows))
    newer_drained = Event()
    def resolve(row, manifest, captures):
        if int(row["number"]) < 4:
            assert newer_drained.wait(timeout=20)
        if row["number"] == "4":
            newer_drained.set()
        document = parser._parse_html_document(captures.read(SOURCE), manifest, source_url=SOURCE)
        return {**document, "id": row["id"], "number": row["number"]}
    monkeypatch.setattr(full_text, "resolve", resolve)
    report = acquire.acquire(inventory=inventory, state=tmp_path / "state", output=tmp_path / "full",
                             workers=2, fetch=lambda _: ACT.read_bytes(), manifest=MANIFEST)
    assert report == {"full_text": 7, "pending": 0, "failed": 0}


def test_camara_lookup_recovers_original_catalogued_in_previous_year(tmp_path, monkeypatch):
    from io import BytesIO
    from pypdf import PdfWriter
    from overlay.ingest.parsers.sp_municipal import full_text, pdf_text
    row = {**ROW, "number": "239", "date": "1944-01-01", "doc_type": "decreto.lei",
           "id": "urn:jl:sp_municipal:decreto.lei:1944-01-01;239"}
    expected = "https://www.saopaulo.sp.leg.br/iah/fulltext/decretoslei/DLEI0239-1943.pdf"
    record = (f'<td>DECRETO-LEI Nº 239 31/12/1943 (<a href="{expected}">texto original</a>)</td>'
              '<td>Ementa:</td><td> </td><td>Abre crédito especial para obras públicas.</td>').encode()
    html = '<html><body><div class="bx-ementa">Abre crédito especial para obras públicas.</div></body></html>'.encode()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    buffer = BytesIO()
    writer.write(buffer)
    def fetch(url):
        if url == expected:
            return buffer.getvalue()
        if "/cgi-bin/" in url:
            return record
        return html
    captures = full_text.Captures(tmp_path / "captures", fetch)
    monkeypatch.setattr(pdf_text, "embedded", lambda _: [
        "DECRETO-LEI Nº 239 DE 31 DE DEZEMBRO DE 1943\nArt. único — Abre crédito especial para obras públicas."
    ])
    doc = full_text.resolve(row, MANIFEST, captures)
    assert doc["source_url"] == expected
    assert doc["original_facsimile"]["camara_date"] == "1943-12-31"


def test_verified_pdf_heading_keeps_all_original_pages_when_transcription_fails(tmp_path, monkeypatch):
    from io import BytesIO
    from pypdf import PdfWriter
    from overlay.ingest.parsers.sp_municipal import full_text, pdf_text
    writer = PdfWriter()
    for _ in range(2):
        writer.add_blank_page(width=100, height=100)
    buf = BytesIO()
    writer.write(buf)
    def fetch(url):
        return buf.getvalue() if url.endswith(".pdf") else b"<html><body>Sem texto</body></html>"
    captures = full_text.Captures(tmp_path / "captures", fetch)
    pages = ["LEI Nº 13.392 DE 17 DE JULHO DE 2002\nArt. 1º Texto.", ""]
    monkeypatch.setattr(pdf_text, "embedded", lambda _: pages)
    monkeypatch.setattr(pdf_text, "scanned", lambda _, **kwargs: pages)
    with pytest.raises(ValueError, match="page"):
        full_text.resolve(ROW, MANIFEST, captures)
    [path] = list((tmp_path / "facsimiles").rglob("*.json"))
    receipt = json.loads(path.read_text())
    assert receipt["identity_method"] == "official_pdf_heading"
    assert receipt["sha256"] == hashlib.sha256(buf.getvalue()).hexdigest()
    assert receipt["pages"] == 2


def test_bound_volume_neighboring_acts_stay_outside_target_transcription():
    from overlay.ingest.parsers.sp_municipal.full_text import pdf_document
    before = "LEI Nº 13.391 DE 16 DE JULHO DE 2002\nArt. 1º Publicação anterior."
    target = "LEI Nº 13.392 DE 17 DE JULHO DE 2002\nArt. único — Disposição da norma selecionada."
    after = "LEI Nº 13.393 DE 18 DE JULHO DE 2002\nArt. 1º Publicação seguinte."
    doc = pdf_document(ROW, MANIFEST, [before + "\n" + target, after], SOURCE, b"%PDF-")
    assert doc["text"] == target
    assert doc["source_page_range"] == {"first": 1, "last": 1, "total": 2}
    assert len(doc["articles"]) == 1
    assert "seguinte" not in doc["articles"][0]["text"]


def test_interrupted_scan_resumes_at_first_unfinished_page(tmp_path, monkeypatch):
    from io import BytesIO
    from subprocess import CompletedProcess
    from pypdf import PdfWriter
    from overlay.ingest.parsers.sp_municipal import pdf_text
    writer = PdfWriter()
    for _ in range(2):
        writer.add_blank_page(width=100, height=100)
    buf = BytesIO()
    writer.write(buf)
    monkeypatch.setattr(pdf_text, "_ocr_profile", lambda: "test-engine")
    monkeypatch.setattr(pdf_text.shutil, "which", lambda executable: f"/test/bin/{executable}")
    rendered = []
    interrupted = True
    def run(args, **kwargs):
        nonlocal interrupted
        if args[0] == "pdftoppm":
            rendered.append(int(args[args.index("-f") + 1]))
        elif rendered[-1] == 2 and interrupted:
            interrupted = False
            raise RuntimeError("interrupted OCR")
        return CompletedProcess(args, 0, f"Page {rendered[-1]}".encode(), b"")
    monkeypatch.setattr(pdf_text.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="interrupted"):
        pdf_text.scanned(buf.getvalue(), cache_dir=tmp_path)
    assert pdf_text.scanned(buf.getvalue(), cache_dir=tmp_path) == ["Page 1", "Page 2"]
    assert rendered == [1, 2, 2]


def test_overlapping_reader_and_annex_worker_keep_one_official_response(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from overlay.ingest.parsers.sp_municipal import full_text
    pending = Barrier(2)
    def reader(content):
        def fetch(_):
            pending.wait(timeout=10)
            return content
        return full_text.Captures(tmp_path, fetch).read(SOURCE)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(reader, [b"time one", b"time two"])
    assert first == second
    assert first == full_text.Captures(tmp_path, lambda _: pytest.fail("unnecessary fetch")).read(SOURCE)


def test_subject_inflection_for_disputed_dates_requires_printed_identity(tmp_path):
    from overlay.ingest.parsers.sp_municipal import archive, full_text
    url = full_text.archive_url(ROW)
    record = (f'<td>LEI Nº 13.392 16/07/2002 (<a href="{url}">texto original</a>)</td>'
              '<td>Ementa:</td><td></td><td>Dispõe sobre denominação de vias públicas.</td>').encode()
    detail = '<div class="bx-ementa">Dispõe sobre a denominação de via pública.</div>'.encode()
    captures = full_text.Captures(tmp_path / "captures", lambda _: record)
    with pytest.raises(ValueError, match="confirm"):
        archive.lookup(ROW, "13392", captures, detail=(SOURCE, detail))
    _, result = archive.lookup(ROW, "13392", captures, detail=(SOURCE, detail),
                               pdf_identity=("lei", "13392", "2002-07-16"))
    assert result["subject_match"] == "subject_inflection_and_printed_heading"
    assert result["camara_ementa"] != result["prefeitura_ementa"]


def test_resume_reprocesses_old_pdf_without_transcription_provenance():
    import sqlite3
    import zlib
    from overlay.ingest.parsers.sp_municipal import acquire
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE acts(id TEXT PRIMARY KEY, item TEXT, status TEXT, body BLOB)")
    old = {"capture": {"media_type": "application/pdf"}, "text": "original"}
    db.execute("INSERT INTO acts VALUES(?,?,?,?)",
               (ROW["id"], json.dumps(ROW), "full_text", zlib.compress(json.dumps(old).encode())))
    acquire._audit_saved_pdf_boundaries(db)
    assert db.execute("SELECT status,body FROM acts").fetchone() == ("pending", None)


def test_archive_explicit_annex_without_known_extension_and_office_mime(tmp_path):
    from overlay.ingest.parsers.sp_municipal import attachments, full_text
    html = b'<a href="/leis/test/anexo/abc/tabela.docx">Anexo I</a><a href="/leis/test/anexo/abc/original.unknown">Anexo II</a>'
    captures = full_text.Captures(tmp_path / "captures", lambda url: html if url == SOURCE else b"PK\x03\x04document")
    doc = {**ROW, "capture": {"sha256": hashlib.sha256(html).hexdigest()}}
    result = attachments.capture_act(doc, captures)
    assert not result["failures"]
    assert [a["media_type"] for a in result["attachments"]] == [
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/octet-stream"]


def test_separate_heading_ocr_supplies_identity_and_preserves_source_transcription(tmp_path, monkeypatch):
    from io import BytesIO
    from pypdf import PdfWriter
    from overlay.ingest.parsers.sp_municipal import full_text, pdf_text
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    buf = BytesIO()
    writer.write(buf)
    url = full_text.archive_url(ROW)
    html = b"<html><body>Sem texto</body></html>"
    captures = full_text.Captures(tmp_path / "captures", lambda u: buf.getvalue() if u == url else html)
    monkeypatch.setattr(pdf_text, "embedded", lambda _: [""])
    monkeypatch.setattr(pdf_text, "scanned", lambda _, **kwargs: [
        "LEI Nº 13.39H DE 17 DE JULHO DE 2002\nArt. 1º Fica instituído o exemplo."
    ])
    monkeypatch.setattr(pdf_text, "scanned_heading", lambda _: "LEI Nº 13.392 DE 17 DE JULHO DE 2002")
    doc = full_text.resolve(ROW, MANIFEST, captures)
    assert doc["original_facsimile"]["heading_text"].startswith("LEI Nº 13.392")
    assert "13.39H" in doc["text"]


def test_large_raster_with_invisible_text_is_an_ocr_scan():
    from io import BytesIO
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject
    from overlay.ingest.parsers.sp_municipal import pdf_text
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    image = DictionaryObject({NameObject("/Subtype"): NameObject("/Image"),
                              NameObject("/Width"): NumberObject(2000), NameObject("/Height"): NumberObject(3000)})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/XObject"): DictionaryObject({NameObject("/scan"): writer._add_object(image)})})
    stream = DecodedStreamObject()
    stream.set_data(b"q /scan Do Q BT 3 Tr (invisible transcription) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    buf = BytesIO()
    writer.write(buf)
    assert pdf_text.has_hidden_ocr(buf.getvalue())
    stream.set_data(b"q /scan Do Q BT 0 Tr (visible publisher text) Tj ET")
    buf = BytesIO()
    writer.write(buf)
    assert not pdf_text.has_hidden_ocr(buf.getvalue())


def test_comma_abbreviations_preserve_distinct_scanned_articles():
    from overlay.ingest.parsers.sp_municipal.full_text import pdf_document
    text = "LEI Nº 13.392 DE 17 DE JULHO DE 2002\nArt. i.º Redação inicial.\nArt, 2º — Disposição final."
    doc = pdf_document(ROW, MANIFEST, [text], SOURCE, b"%PDF-")
    assert [a["number"] for a in doc["articles"]] == ["1", "2"]
    assert "Disposição final" not in doc["articles"][0]["text"]


def test_longer_subject_uses_specific_particulars_from_printed_act():
    from overlay.ingest.parsers.sp_municipal.archive import _printed_subject_witness
    short = "dispoe sobre permuta de imovel"
    long = "dispoe sobre permuta de imovel a rua coronel lisboa por outro a rua jose maria lisboa"
    body = "Dispõe sobre permuta de imóvel. Art. 1º Na Rua Coronel Lisboa por outro na Rua José Maria Lisboa."
    assert _printed_subject_witness(short, long, body)
    assert not _printed_subject_witness(short, long, body.replace("José Maria", "Afonso"))


def test_signed_closing_and_catalogue_resolve_damaged_heading_year_only():
    from overlay.ingest.parsers.sp_municipal.full_text import pdf_document
    raw = ("LEI Nº 13.392 DE 17 DE JULHO DE 2007\nArt. 1º Fica instituído o exemplo.\n"
           "Prefeitura Municipal de São Paulo, 17 de julho de 2002,\nO Prefeito,\nAssinatura.")
    catalogue = {"catalogue_url": "https://www.saopaulo.sp.leg.br/exemplo"}
    doc = pdf_document(ROW, MANIFEST, [raw], SOURCE, b"%PDF-", catalogue=catalogue)
    assert doc["printed_signature"]["whole_page_heading_date"] == "2007-07-17"
    assert doc["printed_signature"]["date"] == "2002-07-17"
    with pytest.raises(ValueError, match="identity"):
        pdf_document(ROW, MANIFEST, [raw.replace("13.392", "13.391")], SOURCE, b"%PDF-", catalogue=catalogue)
    with pytest.raises(ValueError, match="identity"):
        pdf_document(ROW, MANIFEST, [raw], SOURCE, b"%PDF-")


def test_facsimile_pass_retains_original_pages_without_promoting_text_status(tmp_path):
    from io import BytesIO
    import sqlite3
    from pypdf import PdfWriter
    from overlay.ingest.parsers.sp_municipal import acquire, facsimiles, full_text
    inv = tmp_path / "inventory.jsonl"
    inv.write_text(json.dumps(ROW) + "\n")
    ledger = tmp_path / "state.sqlite"
    with sqlite3.connect(ledger) as db:
        acquire._initialize(db, inv)
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    buf = BytesIO()
    writer.write(buf)
    url = full_text.archive_url(ROW)
    record = f'<td>LEI Nº 13.392 17/07/2002 (<a href="{url}">texto original</a>)</td>'.encode()
    calls = []
    def fetch(target):
        calls.append(target)
        return buf.getvalue() if target == url else record
    options = dict(ledger=ledger, state=tmp_path, fetch=fetch)
    assert facsimiles.run(**options)["captured"] == 1
    assert facsimiles.run(**options)["attempted"] == 0
    assert len(calls) == 2
    with sqlite3.connect(ledger) as db:
        assert db.execute("select status,body from acts").fetchone() == ("pending", None)


def test_facsimile_receipt_retains_independent_heading_and_catalogue_proof(tmp_path):
    from overlay.ingest.parsers.sp_municipal import archive, full_text
    cap = full_text.Captures(tmp_path / "captures", None)
    base = {"id": ROW["id"], "sha256": "first", "source_url": SOURCE}
    archive.save_receipt(cap, "facsimiles", {**base, "catalogue_url": "catalogue", "identity_method": "camara_catalogue"})
    archive.save_receipt(cap, "facsimiles", {**base, "heading_text": "printed title", "identity_method": "official_pdf_heading"})
    archive.save_receipt(cap, "facsimiles", {**base, "sha256": "second", "source_url": "other"})
    [path] = list((tmp_path / "facsimiles").rglob("*.json"))
    receipt = json.loads(path.read_text())
    assert receipt["sha256"] == "first" and receipt["identity_method"] == "camara_catalogue"
    assert receipt["heading_text"] == "printed title"
    assert receipt["alternate_originals"][0]["sha256"] == "second"


def test_facsimile_resume_reports_previously_unverified_pending_ids(tmp_path):
    from contextlib import closing
    import sqlite3
    from overlay.ingest.parsers.sp_municipal import acquire, facsimiles
    inv = tmp_path / "inventory.jsonl"
    inv.write_text(json.dumps(ROW) + "\n")
    dbpath = tmp_path / "state.sqlite"
    with closing(sqlite3.connect(dbpath)) as db:
        acquire._initialize(db, inv)
    options = dict(ledger=dbpath, state=tmp_path, fetch=lambda _: b"<html>No original</html>")
    assert facsimiles.run(**options)["unverified"] == 1
    report = facsimiles.run(**options)
    assert report["attempted"] == 0 and report["prior_unverified"] == 1


def test_nineteenth_century_title_number_and_dated_issuer_are_linked():
    from overlay.ingest.parsers.sp_municipal import full_text
    body = ("LEI N. 7\nDistingue os dois poderes municipaes.\nArt. 1.º Texto da lei.\n"
            "Intendencia de Justiça e Policia da Camara Municipal de S. Paulo, 28 de novembro de 1892.\nO Intendente,")
    identity, evidence = full_text.printed_number_and_closing([body])
    assert identity == ("lei", "7", "1892-11-28")
    assert evidence["printed_number_line"] == "LEI N. 7"
    assert full_text.printed_number_and_closing([body + "\nLEI N. 8"]) is None
    assert full_text.printed_number_and_closing([body.split("Intendencia")[0]]) is None


def test_facsimile_pass_accepts_publisher_pdf_that_self_identifies_an_unlisted_act(tmp_path, monkeypatch):
    from io import BytesIO
    from pypdf import PdfWriter
    from overlay.ingest.parsers.sp_municipal import facsimiles, full_text, pdf_text
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    buf = BytesIO()
    writer.write(buf)
    url = full_text.archive_url(ROW)
    cap = full_text.Captures(tmp_path / "captures", lambda u: buf.getvalue() if u == url else b"<html>Absent</html>")
    monkeypatch.setattr(pdf_text, "embedded", lambda _: ["LEI Nº 13.392 DE 17 DE JULHO DE 2002"])
    result = facsimiles.original(ROW, cap)
    assert result["source_url"] == url and result["identity_method"] == "official_pdf_heading"


def test_repeated_heading_on_rectification_keeps_the_promulgated_law():
    from overlay.ingest.parsers.sp_municipal import full_text
    text = ("LET Nº 11.862 » DE 11 DE SETEMBRO DE 1995\n"
            "A Câmara decretou e eu promulgo a seguinte lei:\n"
            ". Art. 1º - Fica instituído o Dia do Corinthians.\n"
            ") Art.. 2º - Esta lei entra em vigor na data da publicação.\n"
            "Retificação da publicação do dia 12/setembro/1995\n\n"
            "LEI Nº 11.862, DE 11 DE SETEMBRO DE 1995\nNo secretariado - Leia-se como segue.")
    row = {"doc_type": "lei", "number": "11862", "date": "1995-09-11"}
    assert full_text.isolate_act(text, row, {"camara_date": row["date"]}) == text
    assert [full_text.article_number(mark) for mark in full_text.ARTICLE.finditer(text)] == ["1", "2"]
    unrelated = text.replace("LET Nº 11.862", "LET Nº 11.861")
    assert "Corinthians" not in full_text.isolate_act(unrelated, row, {"camara_date": row["date"]})


def test_catalogue_misspelling_requires_independently_confirmed_heading(tmp_path):
    from overlay.ingest.parsers.sp_municipal import archive, full_text
    url = full_text.archive_url(ROW)
    record = (f'<td>LEI Nº 13.392 16/07/2002 (<a href="{url}">texto original</a>)</td>'
              '<td>Ementa:</td><td></td><td>Dispõe sobre denominação de vias públicas.</td>').encode()
    captures = full_text.Captures(tmp_path / "captures", lambda _: record)
    detail = '<div class="bx-ementa">Dispõe sobre denominação de vias publicoas.</div>'.encode()
    with pytest.raises(ValueError, match="confirm"):
        archive.lookup(ROW, "13392", captures, detail=(SOURCE, detail), printed_text="artigo")
    _, proof = archive.lookup(ROW, "13392", captures, detail=(SOURCE, detail), printed_text="artigo",
                              pdf_identity=("lei", "13392", "2002-07-16"))
    assert proof["subject_match"] == "catalogue_typography_and_printed_heading"


def test_printed_historical_month_uses_the_date_parser_accent_normalization():
    from overlay.ingest.parsers.sp_municipal.full_text import pdf_heading
    assert pdf_heading("DECRETO-LEI N. 167, DE 19 DE AGÓSTO DE 1942") == ("decreto.lei", "167", "1942-08-19")
    assert pdf_heading("DECRETO-LEI N. 167, DE 19 DE INEXISTENTE DE 1942") is None


@pytest.mark.parametrize("title, expected", [
    ("LEI Nº 11.798,. DE 9 DE JUNHO DE 1995", ("lei", "11798", "1995-06-09")),
    ("LEI Nº 11.957 , DE 20- DE DEZEMBRO DE 1995", ("lei", "11957", "1995-12-20")),
    ("LEI Nº 11.900. DE 17 DE OUTUBRO. DE 1995", ("lei", "11900", "1995-10-17")),
    ("LEI Nº 11.900 DE 17 DE INVÁLIDO DE 1995", None),
])
def test_punctuation_between_printed_heading_fields(title, expected):
    from overlay.ingest.parsers.sp_municipal.full_text import pdf_heading
    assert pdf_heading(title) == expected


def test_selects_only_target_entries_in_a_shared_gazette_rectification():
    from overlay.ingest.parsers.sp_municipal.full_text import pdf_document
    original = "LEI Nº 13.392, DE 17 DE JULHO DE 2002\nArt. 1º - Fica vigente a lei."
    notice = "Retificação da publicação do dia 16/julho/2002"
    other = "LEI Nº 13.390, DE 17 DE JULHO DE 2002\nLeia-se segunda via do outro ato."
    ours = "LEI Nº 13.392, DE 17 DE JULHO DE 2002\nLeia-se a data correta."
    doc = pdf_document(ROW, MANIFEST, [original, notice, other, ours], SOURCE, b"%PDF-")
    assert original in doc["text"] and ours in doc["text"] and other not in doc["text"]
    assert doc["source_page_sections"] == [{"first": 1, "last": 2}, {"first": 4, "last": 4}]


def test_scanned_act_annexes_use_both_city_publisher_indexes(tmp_path):
    from overlay.ingest.parsers.sp_municipal import attachments, full_text
    url = full_text.archive_url(ROW)
    pdf = b"%PDF-1.4 original scan"
    consolidated, original = full_text.prefeitura_urls(ROW)
    targets = {url: pdf, consolidated: b"<html></html>", original: b'<a href="/anexo/test.pdf">Anexo I</a>',
               "https://legislacao.prefeitura.sp.gov.br/anexo/test.pdf": b"%PDF-1.4 annex"}
    captures = full_text.Captures(tmp_path / "captures", targets.__getitem__)
    result = attachments.capture_act({**ROW, "source_url": url, "prefeitura_inventory_url": SOURCE,
                                      "capture": {"media_type": "application/pdf",
                                                  "sha256": hashlib.sha256(pdf).hexdigest()}}, captures)
    assert not result["failures"] and len(result["attachments"]) == 1
    assert {i["source_url"] for i in result["publisher_indexes"]} == {consolidated, original}
    assert result["source_sha256"] == hashlib.sha256(pdf).hexdigest()


def test_verified_crop_identifies_damaged_number_only_in_single_act_scan():
    from overlay.ingest.parsers.sp_municipal.full_text import isolate_act
    raw = "LEI Nº 13.399, DE 17 DE JULHO DE 2002\nArt. 1º - Vigência."
    evidence = {"heading_text": "LEI Nº 13.392, DE 17 DE JULHO DE 2002", "camara_date": ROW["date"]}
    assert isolate_act(raw, ROW, evidence) == raw
    with pytest.raises(ValueError):
        isolate_act(raw + "\nLEI Nº 13.398, DE 17 DE JULHO DE 2002\nArt. 1º - Outra lei.", ROW, evidence)


def test_consolidated_text_takes_status_only_from_matching_publisher_record(tmp_path):
    from overlay.ingest.parsers.sp_municipal import full_text
    detail = (parser.REPO_ROOT / "overlay/fixtures/raw/sp_municipal/lei13392_2002_detail.html").read_bytes()
    def resolve(detail_html):
        captures = full_text.Captures(tmp_path / hashlib.sha256(detail_html).hexdigest(),
                                      lambda url: detail_html if url.endswith("/detalhe") else ACT.read_bytes())
        return full_text.resolve(ROW, MANIFEST, captures)
    revoked = resolve(detail.replace(b"ALTERADO", b"REVOGADO(A)"))
    assert revoked["status"] == "revoked"
    assert revoked["status_evidence"]["value"] == "REVOGADO(A)"
    assert revoked["capture"]["sha256"] != revoked["status_evidence"]["sha256"]
    assert resolve(detail)["status"] == "unknown"
    wrong = resolve(detail.replace(b"13.392", b"13.393").replace(b"ALTERADO", b"REVOGADO(A)"))
    assert wrong["status"] == "unknown" and wrong["status_lookup"]["result"] == "identity_unconfirmed"
    assert resolve(ACT.read_bytes())["status"] == "unknown"


def test_status_backfill_preserves_text_and_clears_unsubstantiated_force_claim(tmp_path):
    import sqlite3
    import zlib
    from overlay.ingest.parsers.sp_municipal import full_text, status
    ledger = tmp_path / "state.sqlite"
    original = {"status": "in_force", "text": "artigo original", "id": ROW["id"]}
    with sqlite3.connect(ledger) as db:
        db.execute("CREATE TABLE acts(id TEXT, item TEXT, status TEXT, body BLOB)")
        db.execute("INSERT INTO acts VALUES(?,?,?,?)",
                   (ROW["id"], json.dumps(ROW), "full_text", zlib.compress(json.dumps(original).encode())))
    captures = full_text.Captures(tmp_path / "captures", lambda _: ACT.read_bytes())
    assert status.refresh(ledger, captures, 1) == {"unsupported_withdrawn": 1, "checked": 1, "failed": 0}
    assert status.refresh(ledger, captures, 1)["checked"] == 0
    with sqlite3.connect(ledger) as db:
        doc = json.loads(zlib.decompress(db.execute("SELECT body FROM acts").fetchone()[0]))
    assert doc["text"] == original["text"] and doc["status"] == "unknown"
    assert doc["status_lookup"]["result"] == "field_unavailable"


def test_export_reads_committed_wal_and_restores_without_sidecars(tmp_path):
    import sqlite3
    from overlay.ingest.parsers.sp_municipal import acquire
    state = tmp_path / "state"
    state.mkdir()
    source = state / "state.sqlite"
    inventory = tmp_path / "inventory.jsonl"
    inventory.write_text(json.dumps(ROW) + "\n")
    output = tmp_path / "reader.sqlite"
    with sqlite3.connect(source) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        acquire._initialize(writer, inventory)
        writer.execute("UPDATE acts SET status='failed',error='publisher unavailable'")
        writer.commit()
        assert Path(str(source) + "-wal").exists()
        report = acquire.backup_ledger(state, output)
        writer.execute("UPDATE acts SET status='pending',error=NULL")
        writer.commit()
        with pytest.raises(ValueError, match="live acquisition"):
            acquire.backup_ledger(state, source)
    assert report["statuses"] == {"failed": 1} and report["acts"] == 1
    assert report["inventory_sha256"] == hashlib.sha256(inventory.read_bytes()).hexdigest()
    with sqlite3.connect(output.as_uri() + "?immutable=1", uri=True) as restored:
        assert restored.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert restored.execute("SELECT error FROM acts").fetchone() == ("publisher unavailable",)
    assert not Path(str(output) + "-wal").exists()


def test_bounded_parallel_refresh_reaches_middle_inventory_and_resumes(tmp_path, monkeypatch):
    from overlay.ingest.parsers.sp_municipal import acquire, full_text
    rows = [{**ROW, "number": str(n), "id": f"urn:jl:sp_municipal:lei:2002-07-17;{n}"} for n in range(1, 17)]
    inventory = tmp_path / "inventory.jsonl"
    inventory.write_text("".join(json.dumps(r) + "\n" for r in rows))
    seen = []
    def resolve(row, manifest, captures):
        seen.append(row["number"])
        doc = parser._parse_html_document(captures.read(SOURCE), manifest, source_url=SOURCE)
        return {**doc, "id": row["id"], "number": row["number"]}
    monkeypatch.setattr(full_text, "resolve", resolve)
    options = dict(inventory=inventory, state=tmp_path / "state", output=tmp_path / "full", workers=4,
                   fetch=lambda _: ACT.read_bytes(), manifest=MANIFEST)
    assert acquire.acquire(**options, limit=4)["pending"] == 12
    assert set(seen) == {"1", "8", "9", "16"}
    assert acquire.acquire(**options)["full_text"] == 16
    assert len(seen) == len(set(seen)) == 16


def test_two_printed_dates_and_subject_confirm_close_catalogue_discrepancy():
    from overlay.ingest.parsers.sp_municipal.full_text import signed_closing
    text = ("DECRETO-LEI N.º 182, DE 5 DE DEZEMBRO DE 1942\n"
            "Dispõe sobre modificação do alinhamento de via pública.\n"
            "Art. 1.º — Fica modificado o alinhamento da via.\n"
            "Prefeitura Municipal de São Paulo, 5 de dezembro de 1942,\nO Prefeito,\nFrancisco Prestes Maia")
    row = {"doc_type": "decreto.lei", "number": "182", "date": "1942-12-06"}
    cat = {"catalogue_url": SOURCE, "camara_date": "1942-12-03",
           "matched_ementa": "dispoe sobre modificacao do alinhamento de via publica"}
    assert signed_closing(text, row, cat)["date"] == "1942-12-05"
    assert signed_closing(text.replace("5 de dezembro", "3 de novembro"), row, cat) is None
    assert signed_closing(text, row, {**cat, "matched_ementa": "orcamento municipal"}) is None


def test_plp_compiled_edition_preserves_raw_revision_and_reads_current_provisions(tmp_path):
    from overlay.ingest.parsers.sp_municipal import full_text, plp
    heading = "LEI Nº 13.392, DE 17 DE JULHO DE 2002"
    html = (f"<html><head><title>{heading}</title></head><body>"
            f"<!-- #BeginEditable 'epigrafe' --><div>{heading}</div><!-- #EndEditable 'epigrafe' -->"
            "<!-- #BeginEditable 'artigos' --><div class='preambulo'><p>Promulga a seguinte lei.</p>"
            "<p><strike>Art. 1º - Texto superado.</strike></p><p>Art. 1º - Texto vigente.</p>"
            "<p>Prefeitura Municipal de São Paulo.</p></div><!-- #EndEditable 'artigos' -->"
            "</body></html>").encode()
    captures = full_text.Captures(tmp_path / "captures", lambda _: html)
    doc = plp.resolve(ROW, MANIFEST, captures, "13392")
    assert doc["capture"]["sha256"] == hashlib.sha256(html).hexdigest() and doc["consolidated"]
    assert "superado" not in doc["text"] and "superado" not in doc["articles"][0]["text"]
    assert "Promulga" in doc["text"] and "Prefeitura Municipal" in doc["text"]
    with pytest.raises(ValueError, match="signature"):
        plp.resolve({**ROW, "date": "2002-07-16"}, MANIFEST, captures, "13392")


def test_wholly_repealed_plp_body_preserves_historical_articles_and_repeal_citation(tmp_path):
    from overlay.ingest.parsers.sp_municipal import full_text, plp
    title = "LEI Nº 13.392, DE 17 DE JULHO DE 2002"
    html = (f"<html><head><title>{title}</title></head><body>"
            f"<!-- #BeginEditable 'epigrafe' --><div>{title}</div><!-- #EndEditable -->"
            "<!-- #BeginEditable 'revoga/vigencia/vide/ementa' --><div class='vigencia'>"
            "<a>Revogada por Lei nº 14.485 de 2007</a></div><!-- #EndEditable -->"
            "<!-- #BeginEditable 'artigos' --><div class='preambulo'><span class='tachado'>"
            "<p>Art. 1º - Disposição histórica.</p></span></div><!-- #EndEditable --></body></html>").encode()
    captures = full_text.Captures(tmp_path / "captures", lambda url: ACT.read_bytes() if url.endswith("/detalhe") else html)
    doc = full_text.with_publisher_status(plp.resolve(ROW, MANIFEST, captures, "13392"), ROW, captures)
    assert doc["status"] == "revoked" and "histórica" in doc["text"]
    assert doc["status_evidence"]["sha256"] == hashlib.sha256(html).hexdigest()


def test_plp_archives_only_annex_for_same_published_act(tmp_path):
    from overlay.ingest.parsers.sp_municipal import attachments, full_text, plp
    source = plp.ENDPOINT + "?ANO=1995&DOCUMENTO=Atualizado&NUMERO=11935&TIPO=LEI"
    linked = plp.ENDPOINT + "?TIPO=Lei&NUMERO=11935&ANO=1995&DOCUMENTO=ANEXO&Anexo=1"
    other = linked.replace("11935", "11936")
    body = f'<a href="{linked}">Anexo único</a><a href="{other}">Outro ato</a>'.encode()
    captures = full_text.Captures(tmp_path / "captures", {source: body, linked: b"%PDF-1.6 annex"}.__getitem__)
    doc = {"id": ROW["id"], "source_url": source, "capture": {"sha256": hashlib.sha256(body).hexdigest()}}
    report = attachments.capture_act(doc, captures)
    assert not report["failures"]
    [annex] = report["attachments"]
    assert annex["source_url"] == linked and annex["media_type"] == "application/pdf"


def test_plp_discrepant_day_needs_city_subject_and_signed_date(tmp_path):
    from overlay.ingest.parsers.sp_municipal import plp, full_text
    row = {**ROW, "date": "2002-07-16"}
    notice = "Modifica as condições dos servidores da Lei nº 11.633."
    html = f"<!-- #BeginEditable 'revoga/vigencia/vide/ementa' --><div class='ementa'>{notice}</div><!-- #EndEditable -->"
    body = "Prefeitura do Município de São Paulo, aos 17 de julho de 2002.\nO Prefeito."
    city = '<div class="bx-ementa">Modifica as condições dos servidores da Lei 11633. PL 538/94</div>'.encode()
    captures = full_text.Captures(tmp_path / "captures", lambda _: city)
    assert plp.dated_identity(row, ("lei", "13392", "2002-07-17"), html, body, captures)["plp_date"] == "2002-07-17"
    with pytest.raises(ValueError, match="subjects"):
        plp.dated_identity(row, ("lei", "13392", "2002-07-17"), html.replace("11.633", "11.634"), body, captures)


def test_plp_quoted_replacement_articles_stay_with_the_amending_article():
    from overlay.ingest.parsers.sp_municipal.plp import amendment_articles
    body = ('Art. 1º - Os artigos passam a ter a seguinte redação:\n'
            '"Art. 5º - Primeira regra.\nArt. 6º - Segunda regra."\nArt. 2º - Vigência.')
    articles = amendment_articles(body)
    assert [a["number"] for a in articles] == ["1", "2"]
    assert 'Art. 6º' in articles[0]["text"]
    with pytest.raises(ValueError, match="boundary"):
        amendment_articles(body.replace('regra."', 'regra.'))


def test_gazette_leaf_retains_official_provenance_separately_from_legal_annexes(tmp_path):
    from io import BytesIO
    from pypdf import PdfWriter
    from overlay.ingest.parsers.sp_municipal import attachments, full_text
    leaf = "/1995/diario oficial do municipio/novembro/24/pag_0001_ABC.pdf"
    from urllib.parse import urlencode
    cited = "https://www.imprensaoficial.com.br/DO/BuscaDO.aspx?" + urlencode({"link": leaf})
    url = "https://www.imprensaoficial.com.br/DO/GatewayPDF.aspx?" + urlencode({"link": leaf})
    raw = f"<!-- #BeginEditable 'Observacao' --><a href='{cited}'>Diário Oficial, p. 1</a><!-- #EndEditable -->".encode()
    writer = PdfWriter()
    writer.add_blank_page(width=10, height=10)
    data = BytesIO()
    writer.write(data)
    captures = full_text.Captures(tmp_path / "captures", {url: data.getvalue()}.__getitem__)
    pages, unresolved, failures = attachments.gazette_pages(raw, captures)
    assert not unresolved and not failures
    assert pages[0]["cited_url"] == cited and pages[0]["source_url"] == url
    assert pages[0]["sha256"] == hashlib.sha256(data.getvalue()).hexdigest()


def test_multipart_gazette_requires_every_original_leaf_and_retains_table_extents(tmp_path, monkeypatch):
    from overlay.ingest.parsers.sp_municipal import full_text, gazette
    leaves = []
    source = {}
    for n in range(64, 70):
        url = f"https://publisher.example/page-{n}.pdf"
        raw = f"%PDF-page-{n}".encode()
        leaves.append({"page": n, "source_url": url, "sha256": hashlib.sha256(raw).hexdigest()})
        source[url] = raw
    monkeypatch.setitem(gazette.CASE, "pages", leaves)
    monkeypatch.setattr(gazette, "table_text", lambda _, leaf, top, bottom: f"table from page {leaf['page']}")
    row = {**ROW, "id": gazette.CASE["id"], "doc_type": "decreto.lei", "date": "1940-11-29"}
    captures = full_text.Captures(tmp_path / "acquisition/captures", source.__getitem__)
    doc = gazette.resolve(row, MANIFEST, captures)
    assert [a["number"] for a in doc["articles"]] == [str(i) for i in range(1, 9)]
    assert [leaf["page"] for leaf in doc["gazette_pages"]] == list(range(64, 70))
    assert [part["page"] for part in doc["articles"][2]["gazette_table_regions"]] == list(range(64, 70))
    assert "table from page 68" in doc["text"]
    assert doc["capture_scope"] == "first_gazette_page"
    assert doc["transcription"]["table_quality"] == "machine_transcription_unreviewed"
    source[leaves[3]["source_url"]] += b"changed"
    corrupted = full_text.Captures(tmp_path / "other/captures", source.__getitem__)
    with pytest.raises(ValueError, match="page 67"):
        gazette.resolve(row, MANIFEST, corrupted)


def test_historical_plp_edition_after_archive_miss(tmp_path):
    from overlay.ingest.parsers.sp_municipal import full_text, plp
    row = {**ROW, "date": "1979-10-29", "number": "8989",
           "id": "urn:jl:sp_municipal:lei:1979-10-29;8989",
           "source_url": "https://legislacao.prefeitura.sp.gov.br/leis/lei-8989-de-29-de-outubro-de-1979"}
    heading = "LEI Nº 8.989, DE 29 DE OUTUBRO DE 1979"
    html = (f"<html><head><title>{heading}</title></head><body><!-- #BeginEditable 'epigrafe' -->{heading}<!-- #EndEditable -->"
            "<!-- #BeginEditable 'artigos' --><p>Art. 1º - Disposição de teste.</p><!-- #EndEditable --></body></html>").encode()
    seen = []
    def fetch(url):
        seen.append(url)
        if url.startswith(plp.ENDPOINT):
            return html
        raise FileNotFoundError(url)
    doc = full_text.resolve(row, MANIFEST, full_text.Captures(tmp_path / "captures", fetch))
    assert doc["id"] == row["id"] and doc["capture"]["sha256"] == hashlib.sha256(html).hexdigest()
    assert seen.index(full_text.archive_url(row)) < next(i for i, url in enumerate(seen) if url.startswith(plp.ENDPOINT))


def test_unnumbered_retirement_decree_requires_operative_text_and_dated_signature():
    from overlay.ingest.parsers.sp_municipal.full_text import pdf_document

    row = dict(ROW, doc_type="decreto", number="284", date="1942-01-05")
    body = ("DECRETO N.º 284, DE 5 DE JANEIRO DE 1942\n"
            "Aposenta o servidor.\nO Prefeito resolve aposentar o servidor no cargo de auxiliar.\n"
            "Prefeitura do Município de São Paulo, 5 de janeiro de 1942.\nO Prefeito,\nFrancisco Prestes Maia")
    doc = pdf_document(row, MANIFEST, [body], SOURCE, b"original")
    assert doc["text"] == body and doc["articles"] == []
    wrapped = body.replace("resolve aposentar", "resolve apo-\nsentar").replace("Paulo, 5", "Paulo. 5")
    recovered = pdf_document(row, MANIFEST, [wrapped], SOURCE, b"original")
    assert recovered["text"] == wrapped and recovered["articles"] == []
    for incomplete in (body.replace("resolve aposentar", "considera"), body.replace("O Prefeito,\n", ""),
                       body.replace("5 de janeiro de 1942.", "6 de janeiro de 1942.")):
        with pytest.raises(ValueError, match="no identifiable statutory article"):
            pdf_document(row, MANIFEST, [incomplete], SOURCE, b"original")


def test_archived_decreto_279_article_labels_preserve_ocr():
    from overlay.ingest.parsers.sp_municipal.full_text import pdf_document
    row = dict(ROW, doc_type="decreto", number="279", date="1941-12-20")
    body = ("DECRETO N.º 279, DE 20 DE DEZEMBRO DE 1941\nDecreta:\n"
            "Art: 1.º — Pica aprovado o plano de modificação.\n"
            "At. 2.º — Revogam-se as disposições em contrário.\nAt. 3 páginas de arquivo.")
    doc = pdf_document(row, MANIFEST, [body], SOURCE, b"original")
    assert [a["number"] for a in doc["articles"]] == ["1", "2"]
    assert doc["articles"][0]["text"].startswith("Art: 1.º — Pica")
    assert doc["text"] == body
