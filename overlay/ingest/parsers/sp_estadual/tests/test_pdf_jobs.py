import hashlib

from overlay.ingest.parsers.sp_estadual import normalize, pdf_jobs, result_cache
from overlay.ingest.parsers.sp_estadual.acquire import atomic_gzip


def test_deferred_pdf_job_resumes_and_publishes_to_the_original_evidence_cache(tmp_path, monkeypatch):
    base = {"text": "Official summary"}
    data = b"%PDF-example"
    sha = hashlib.sha256(data).hexdigest()
    proof = {"url":"https://www.al.sp.gov.br/a.pdf","file":"document.gz","sha256":sha,"retrieved_at":"2026-12-04"}
    atomic_gzip(tmp_path / proof["file"], data)
    queue = tmp_path / "jobs"
    monkeypatch.setenv("JL_ALESP_PDF_QUEUE", str(queue))
    monkeypatch.setattr(result_cache, "reader_version", lambda: "fixture")
    cache = tmp_path/"cache"/"a.json.gz"
    pdf_jobs.enqueue(cache, base, proof, (None,None,False))
    pdf_jobs.enqueue(cache, base, proof, (None,None,False))
    assert len(list(queue.glob("*.job.gz"))) == 1
    def read(source, raw, url, digest, stamp, **kwargs):
        assert raw == data and digest == sha and kwargs["defer_pdf_ocr"] is False
        return {**source, "text":"Complete source"}
    monkeypatch.setattr(normalize, "normalize", read)
    pdf_jobs.process_one(tmp_path, next(queue.glob("*.job.gz")))
    assert result_cache.read(cache) == ({"text":"Complete source"}, "verified")
    assert (queue/"completed").exists() and not list(queue.glob("*.job.gz"))


def test_cached_job_restores_completion_signal_after_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(result_cache, "reader_version", lambda: "fixture")
    monkeypatch.setenv("JL_ALESP_PDF_QUEUE", str(tmp_path / "jobs"))
    cache = tmp_path / "cache" / "a.json.gz"
    result_cache.store(cache, {"text": "Verified"}, "verified")
    pdf_jobs.enqueue(cache, {}, {}, (None, None, False))
    pdf_jobs.process_one(tmp_path, next((tmp_path / "jobs").glob("*.job.gz")))
    assert (tmp_path / "jobs" / "completed").is_file()
