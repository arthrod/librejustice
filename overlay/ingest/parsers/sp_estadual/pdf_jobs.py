"""Resume full raster-PDF verification independently of publishing partial snapshots."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from . import result_cache
from .acquire import atomic_gzip


def enqueue(cache, base, proof, identity):
    directory = os.getenv("JL_ALESP_PDF_QUEUE")
    if not cache or not directory:
        return
    job = Path(directory) / (cache.name.removesuffix(".json.gz") + ".job.gz")
    if not job.exists():
        payload = {"document": base, "proof": proof, "identity": identity, "cache": str(cache),
                   "reader_version": result_cache.reader_version()}
        atomic_gzip(job, json.dumps(payload, ensure_ascii=False).encode())


def process_one(root, job):
    from .normalize import normalize
    from .transcribe import TranscriptionReview

    with gzip.open(job) as raw:
        task = json.load(raw)
    cache = Path(task["cache"])
    if task["reader_version"] != result_cache.reader_version():
        job.unlink(missing_ok=True)
        return
    if result_cache.read(cache) is not None:
        (job.parent / "completed").touch()
        job.unlink(missing_ok=True)
        return
    base, proof = task["document"], task["proof"]
    number, subject, registered = task["identity"]
    try:
        with gzip.open(root / proof["file"]) as blob:
            data = blob.read()
        if hashlib.sha256(data).hexdigest() != proof["sha256"]:
            raise ValueError("source_digest_mismatch")
        doc = normalize(base, data, proof["url"], proof["sha256"], proof["retrieved_at"],
                        catalog_number=number, catalog_subject=subject, registered=registered, defer_pdf_ocr=False)
        state = "verified"
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        if isinstance(exc, OSError) or isinstance(exc, subprocess.TimeoutExpired) or "unavailable" in str(exc):
            horizon = time.time() + 300
            os.utime(job, (horizon, horizon))
            return
        state = str(exc)
        doc = {**base, "official_body_capture": proof}
        if isinstance(exc, TranscriptionReview):
            sha = proof["sha256"]
            draft = {**exc.draft, "source_url": proof["url"], "source_sha256": sha}
            atomic_gzip(root / "reviews" / sha[:2] / (sha + ".json.gz"), json.dumps(draft).encode())
    result_cache.store(cache, doc, state)
    (job.parent / "completed").touch()
    job.unlink(missing_ok=True)


def follow(root, directory, stop):
    directory.mkdir(parents=True, exist_ok=True)
    while not stop.is_set():
        for job in sorted(directory.glob("*.job.gz")):
            if stop.is_set():
                return
            try:
                if job.stat().st_mtime <= time.time():
                    process_one(root, job)
            except (KeyError, TypeError, EOFError, ValueError) as exc:
                rejected = directory / "malformed"
                rejected.mkdir(exist_ok=True)
                if job.exists():
                    job.replace(rejected / job.name)
                print(f"Malformed PDF job {job.name}: {exc}", file=sys.stderr, flush=True)
            except OSError as exc:
                if job.exists():
                    horizon = time.time() + 300
                    os.utime(job, (horizon, horizon))
                print(f"Deferred PDF {job.name}: {exc}", file=sys.stderr, flush=True)
        stop.wait(10)
