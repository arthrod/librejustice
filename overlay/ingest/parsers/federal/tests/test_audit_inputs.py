from hashlib import sha256

import pytest

from overlay.ingest.parsers.federal.audit_inputs import ranked_ids, read_capture


def test_rank_is_outcome_and_order_independent():
    acts = ["urn:lex:b", "urn:lex:a", "urn:lex:c"]
    expected = sorted(acts, key=lambda act: sha256(b"librejustice/673/f4/v1\0" + act.encode()).digest())
    assert ranked_ids(reversed(acts)) == expected


def test_read_capture_rejects_missing_and_mismatched_bytes(tmp_path):
    edition = {
        "capture": {"collection": "pilot", "file": "publication.html"},
        "sha256": sha256(b"official original").hexdigest(),
    }
    with pytest.raises(FileNotFoundError):
        read_capture(edition, tmp_path)
    (tmp_path / "publication.html").write_bytes(b"different text")
    with pytest.raises(ValueError, match="digest"):
        read_capture(edition, tmp_path)
    (tmp_path / "publication.html").write_bytes(b"official original")
    assert read_capture(edition, tmp_path) == b"official original"
