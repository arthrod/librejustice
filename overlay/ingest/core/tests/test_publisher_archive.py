import json

import pytest

from overlay.ingest.core.publisher_archive import observe


def test_offline_replay_is_bound_to_request_and_exact_publisher_bytes(tmp_path):
    url = "https://example.test/records"
    fetches = []
    def fetch(url, form):
        fetches.append((url, form))
        return b'{"total":3}'

    form = {"year": "2024"}
    assert observe(tmp_path, "2024", url, form, json.loads, fetch) == {"total": 3}
    assert observe(tmp_path, "2024", url, form, json.loads) == {"total": 3}
    assert fetches == [(url, form)]
    with pytest.raises(ValueError, match="request"):
        observe(tmp_path, "2024", url, {"year": "2025"}, json.loads)
    blob = next((tmp_path / "blobs").glob("*.gz"))
    blob.write_bytes(b"broken")
    with pytest.raises(ValueError, match="capture"):
        observe(tmp_path, "2024", url, form, json.loads)


def test_invalid_publisher_response_never_becomes_a_resume_checkpoint(tmp_path):
    with pytest.raises(ValueError):
        observe(tmp_path, "one", "https://example.test/", None, json.loads,
                lambda *args: b"<html>access check</html>")
    assert not (tmp_path / "receipts/one.json").exists()


def test_offline_nested_archive_lookup_produces_no_files(tmp_path):
    data = tmp_path / "absent"
    with pytest.raises(FileNotFoundError):
        observe(data, "one", "https://example.test/", None, json.loads)
    assert not data.exists()
