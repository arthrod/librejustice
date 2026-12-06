import json
from io import BytesIO
from urllib.error import HTTPError

import pytest

from overlay.ingest.parsers.federal import camara_acquisition as scan
from overlay.ingest.parsers.federal import camara_transport as transport


def test_negative_receipt_replays_and_resumes_without_network(tmp_path, monkeypatch):
    url = transport.ORIGIN + "/legin/fed/lei/absent.html"
    raw = b"missing publication"
    captured = transport.Capture(tmp_path)
    monkeypatch.setattr(captured, "open", lambda *args, **kwargs: (_ for _ in ()).throw(
        HTTPError(url, 410, "Gone", {"Content-Type": "text/html"}, BytesIO(raw))))
    with pytest.raises(HTTPError):
        captured._request(url)
    receipts = json.loads((tmp_path / "receipts.json").read_bytes())
    assert receipts[url]["status"] == 410
    assert scan.read_blob(tmp_path, receipts, url) == raw
    for get in [lambda url: scan.replay_get(tmp_path, receipts, url), transport.Capture(tmp_path)._request]:
        with pytest.raises(HTTPError) as error:
            get(url)
        assert error.value.code == 410
    assert scan.walk({"detail_url": url}, lambda url: scan.replay_get(tmp_path, receipts, url),
                     receipts)["errors"][0]["reason"] == "http_410"


def test_walk_follows_linked_editions_and_survives_partial_wrapper(monkeypatch):
    detail, original, compiled, annex, republication = "catalogue", "pub", "updated", "annex", "correction"
    receipts = {url: {"fetched_at": "2026-01-01"} for url in [detail, original, compiled, annex, republication]}
    def discover(raw, url):
        if url == detail:
            return [{"role": "original", "url": original}, {"role": "republication_annex", "url": republication}]
        if url == original:
            return [{"role": "compiled", "url": compiled}, {"role": "annex", "url": annex}]
        raise ValueError("truncated HTML")
    monkeypatch.setattr(scan.camara_publication, "discover", discover)
    def parse(raw, url, role, row, **kwargs):
        if url == compiled:
            raise ValueError("truncated HTML")
        assert kwargs["annex_urls"] == [annex]
        return {"availability": "metadata_only", "publication_gaps": [{"reason": "unverified_attachment"}]}
    monkeypatch.setattr(scan.camara_gate, "parse_version", parse)
    calls = []
    def get(url):
        calls.append(url)
        return url.encode()
    observed = scan.walk({"detail_url": detail}, get, receipts)
    assert calls == [detail, original, compiled, annex, republication]
    assert observed["bucket"] == "metadata_only"
    assert observed["errors"][0]["url"] == compiled
    assert observed["annex_captures"] == {annex: receipts[annex], republication: receipts[republication]}


def test_walk_stops_on_denial():
    def denied(url):
        raise HTTPError(url, 403, "Forbidden", {}, None)
    with pytest.raises(HTTPError) as error:
        scan.walk({"detail_url": "catalogue"}, denied, {})
    assert error.value.code == 403


def test_run_rejects_changed_frozen_baseline(tmp_path, monkeypatch):
    (tmp_path / "receipts.json").write_text("{}")
    monkeypatch.setattr(scan, "matched_rows", lambda: [])
    monkeypatch.setattr(scan.senate_acquisition, "replay", lambda *args: {"ledger_sha256": "wrong"})
    with pytest.raises(ValueError, match="frozen F1"):
        scan.run(tmp_path, tmp_path / "result")


def test_live_lock_precedes_cache_read(tmp_path, monkeypatch):
    import fcntl

    def verify_lock(path):
        with (path / ".capture.lock").open("a") as second:
            with pytest.raises(BlockingIOError):
                fcntl.flock(second, fcntl.LOCK_EX | fcntl.LOCK_NB)
        raise PermissionError("Test stops before a request")

    monkeypatch.setattr(scan, "Capture", verify_lock)
    monkeypatch.setattr(scan, "matched_rows", lambda: [])
    with pytest.raises(PermissionError):
        scan.run(tmp_path, tmp_path / "result", live=True)
