from hashlib import sha256

from overlay.ingest.parsers.federal.truncation_audit import inspect_act, tally


def test_missing_primary_and_bad_digest_are_separate(tmp_path):
    edition = dict(primary=True, source_url="test", role="original", sha256=sha256(b"law").hexdigest(),
                   capture={"collection": "pilot", "file": "publication.html"})
    candidate = dict(id="test", date="1988-01-01", doc_type="decreto", availability="full_text")
    ledger = {"editions": [edition], "replay": {"uncaptured_publications": []}}
    assert inspect_act(candidate, ledger, tmp_path, tmp_path, {})["assessment"] == "missing"
    (tmp_path / "publication.html").write_bytes(b"other")
    assert inspect_act(candidate, ledger, tmp_path, tmp_path, {})["assessment"] == "unreviewable"


def test_unresolved_full_act_prevents_zero_claim_even_when_remaining_399_match():
    rows = [dict(id=str(i), date="1988-01-01", doc_type="decreto", availability="full_text",
                 assessment="matched") for i in range(400)]
    assert tally(rows)["zero_false_full_established"]
    for assessment in ("missing_original", "different_edition", "unreviewable",
                       "incomplete_attachment", "index_overcount"):
        rows[-1]["assessment"] = assessment
        assert not tally(rows)["zero_false_full_established"]
