"""Offline only. A stub records each attempted publisher request."""
from email.message import Message
from io import BytesIO
from urllib.error import HTTPError

import pytest

from overlay.ingest.parsers.sapl import acquire_ac as ac


class Response(BytesIO):
    status = 200
    headers = Message()


def test_serial_restart_denial(tmp_path, monkeypatch):
    now = [10.0]
    monkeypatch.setattr(ac.time, "time", lambda: now[0])
    monkeypatch.setattr(ac.time, "sleep", lambda n: now.__setitem__(0, now[0] + n))
    calls = []

    def fetch(req, timeout):
        calls.append(now[0])
        if len(calls) == 2:
            raise HTTPError(req.full_url, 403, "denied", Message(), None)
        return Response(b"policy")

    client = ac.Host(tmp_path, fetch)
    client.request(ac.ORIGIN + "/robots.txt")
    restart = ac.Host(tmp_path, fetch)
    with pytest.raises(PermissionError):
        restart.request(ac.ORIGIN + "/")
    with pytest.raises(PermissionError):
        ac.Host(tmp_path, fetch).request(ac.ORIGIN + "/")
    assert calls == [70, 130]


def test_source_url_bound_to_frozen_identity():
    assert ac.source_url({"id": 1671, "ano": 2000, "texto_integral":
        "http://sapl.al.ac.leg.br/media/sapl/public/normajuridica/2000/1671/file.doc"}) == (
        ac.ORIGIN + "/media/sapl/public/normajuridica/2000/1671/file.doc")
    for value in ("https://evil.test/file", ac.ORIGIN + "/admin/login", ac.ORIGIN +
                  "/media/sapl/public/normajuridica/2000/55/file.doc"):
        assert ac.source_url({"id": 1671, "ano": 2000, "texto_integral": value}) is None


def test_q2_first_resume_reuses_response_without_network(tmp_path, monkeypatch):
    """Interruption between committing response and recording the row needs zero refetches."""
    from hashlib import sha256

    root = tmp_path / "ac-tier-a" / "generation"
    (root / "policy").mkdir(parents=True)
    monkeypatch.setattr(ac, "DATA", tmp_path)
    now = [100.0]
    monkeypatch.setattr(ac.time, "time", lambda: now[0])
    monkeypatch.setattr(ac.time, "sleep", lambda n: now.__setitem__(0, now[0] + n))
    hits = []
    media = ac.ORIGIN + "/media/sapl/public/normajuridica/2000/1/act.doc"

    class Opener:
        def open(self, req, timeout):
            hits.append(req.full_url)
            assert req.full_url == media
            return Response(b"frozen-source-bytes")

    monkeypatch.setattr(ac, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(ac, "read_queue", lambda root: [
        {"row": {"id": 1, "ano": 2000, "texto_integral": media}},
        {"row": {"id": 2, "ano": 2000, "texto_integral": None}},
    ])
    ac.atomic(root / "policy/robots.txt", b"User-agent: *\nCrawl-delay: 65")
    ac.atomic(root / "policy/home.html", b'<html><body><a href="https://other.test/terms">Terms</a></body></html>')
    ac.save(root / "policy/bootstrap.json", dict(robots_url=ac.ORIGIN + "/robots.txt",
            home_url=ac.ORIGIN + "/", robots_finished_at=1, home_finished_at=67))
    ac.save(root / "host-bootstrap.json", dict(finished=67, interval=65))
    ac.acquire(root, 1, policy_only=True)
    fingerprint = ac.load(root / "policy/current.json")["sha256"]
    ac.acquire(root, 1, approve=fingerprint)
    ac.acquire(root, 1)
    assert now[0] == 132
    assert not (root / "receipts/2.json").exists()
    # Simulate process interruption after committing the HTTP response but before row commit.
    (root / "receipts/1.json").unlink()
    ac.acquire(root, 2)
    ac.acquire(root, 2)
    assert hits == [media]
    receipt = ac.load(root / "receipts/1.json")
    assert (root / "blobs" / receipt["sha256"]).read_bytes() == b"frozen-source-bytes"
    assert receipt["sha256"] == sha256(b"frozen-source-bytes").hexdigest()
    assert ac.load(root / "receipts/2.json")["status"] == "missing_url"
    ac.save(root / "receipts/1.json", dict(receipt, url="https://elsewhere.test"))
    with pytest.raises(ValueError, match="receipt differs"):
        ac.acquire(root, 2)
    ac.save(root / "receipts/1.json", receipt)
    ac.atomic(root / "blobs" / receipt["sha256"], b"incomplete")
    with pytest.raises(ValueError, match="cached bytes mismatch"):
        ac.acquire(root, 2)
    assert hits == [media]


def test_recover_crash_after_response_commit(tmp_path):
    host = ac.Host(tmp_path)
    url = ac.ORIGIN + "/robots.txt"
    ac.save(host.pending, dict(url=url, started=42, interval=90))
    with pytest.raises(RuntimeError, match="unresolved attempt"):
        host.available()
    raw = b"captured"
    ac.atomic(tmp_path / "blobs" / ac.digest(raw), raw)
    ac.save(tmp_path / "responses" / (ac.digest(url.encode()) + ".json"),
            dict(url=url, started=42, finished=47, sha256=ac.digest(raw), bytes=len(raw),
                 http_status=200))
    host.available()
    assert not host.pending.exists()
    assert ac.load(host.clock_path) == dict(finished=47, interval=90)


def test_approval_survives_only_the_display_date(tmp_path, monkeypatch):
    monkeypatch.setattr(ac.time, "time", lambda: 100)
    directory = tmp_path / "policy"
    directory.mkdir()
    ac.atomic(directory / "robots.txt", b"User-agent: *\nCrawl-delay: 60")
    ac.save(directory / "bootstrap.json", dict(robots_url=ac.ORIGIN + "/robots.txt",
            home_url=ac.ORIGIN + "/", robots_finished_at=20, home_finished_at=90))
    host = ac.Host(tmp_path, opener=lambda *args: pytest.fail("unexpected request"))

    def fingerprint(date, terms):
        ac.atomic(directory / "home.html",
                  f"<html><p>Informações foram atualizadas em {date}</p><p>{terms}</p></html>".encode())
        return ac.policy(host)[2]

    first = fingerprint("06/12/2026", "Condições A")
    assert fingerprint("07/12/2026", "Condições A") == first
    assert fingerprint("07/12/2026", "Condições B") != first


def test_self_consistent_reordered_queue_is_refused(tmp_path):
    import json

    encoded, binding = ac.draw()
    queue = json.loads(encoded)
    queue[0], queue[1] = queue[1], queue[0]
    altered = (json.dumps(queue, ensure_ascii=False, sort_keys=True) + "\n").encode()
    ac.atomic(tmp_path / "queue.json", altered)
    ac.save(tmp_path / "draw.json", dict(binding, queue_sha256=ac.digest(altered)))
    with pytest.raises(ValueError, match="queue or Q2 draw"):
        ac.read_queue(tmp_path)
