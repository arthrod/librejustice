from hashlib import sha256

import pytest

from overlay.ingest.parsers.federal import camara_gate as gate
from overlay.ingest.parsers.federal.senate_inventory import encoded


def test_gate_preserves_partial_passages_and_separate_versions(monkeypatch):
    def parse(raw, url, role, row, **kwargs):
        if raw == b"wrong":
            raise ValueError("wrong act")
        if raw == b"partial":
            return {"availability": "metadata_only", "publication_gaps": [{"reason": "unverified_attachment"}]}
        return {"availability": "full_text", "text": "Art. 1 texto", "articles": [{"number": "1"}]}

    monkeypatch.setattr(gate, "parse_version", parse)
    row = {"senate_id": "7"}

    def item(raw, role):
        return {"url": "https://example/" + raw.decode(), "raw": raw, "role": role, "fetched_at": "2026-01-01"}

    partial = item(b"partial", "compiled")
    original = item(b"original", "original")
    wrong = item(b"wrong", "original")
    assert gate.assess(row, [])["bucket"] == "metadata_only"
    assert gate.assess(row, [wrong])["bucket"] == "failed"
    assert gate.assess(row, [partial])["bucket"] == "metadata_only"
    record = gate.assess(row, [wrong, original, partial])
    assert record["bucket"] == "full_text"
    assert [v["role"] for v in record["versions"]] == ["original"]
    assert record["incomplete"][0]["publication_gaps"] == [{"reason": "unverified_attachment"}]
    assert record["errors"][0]["reason"] == "wrong act"


def test_count_each_frozen_act_once_and_keep_existing_full_text(tmp_path):
    rows = [{"senate_id": uid, "date": "1946-01-01", "type": "LEI-n", "number": uid, "tier": "A"}
            for uid in "123"]
    base = [{**row, "bucket": bucket} for row, bucket in
            zip(rows, ["full_text", "metadata_only", "metadata_only"], strict=True)]
    raw = b"".join(encoded(row) for row in base)
    (tmp_path / "acts.jsonl").write_bytes(raw)
    (tmp_path / "summary.json").write_bytes(encoded({"ledger_sha256": sha256(raw).hexdigest(), "acts": 3}))
    records = [{**row, "bucket": bucket, "versions": versions, "incomplete": [], "errors": []}
               for row, bucket, versions in zip(rows[:2], ["failed", "full_text"],
                                                 [[], [{"role": "original"}]], strict=True)]
    report = gate.report(records, rows[:2], tmp_path)
    assert report["matched"]["after"]["A"] == {"failed": 0, "metadata_only": 0, "full_text": 2}
    assert report["acquisition"]["A"]["failed"] == 1
    assert report["all_frozen"]["after"]["A"]["metadata_only"] == 1
    assert report["matched"]["full_text_gain"]["A"] == 1
    assert report["missing_complete_version"]["compiled"] == ["1", "2"]
    for bad in (records[1:], records + records[:1], [{**records[0], "tier": "B"}, records[1]]):
        with pytest.raises(ValueError):
            gate.report(bad, rows[:2], tmp_path)
    (tmp_path / "acts.jsonl").write_bytes(raw + b"\n")
    with pytest.raises(ValueError, match="digest"):
        gate.report(records, rows[:2], tmp_path)
