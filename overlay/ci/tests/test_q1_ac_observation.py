from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

import pytest

from overlay.ci.q1_ac_observation import verify_ac

OVERLAY = Path(__file__).resolve().parents[2]
ARCHIVE = OVERLAY / "verification/q1-651/observations"
KEY = "urn:jl:ac_estadual:sapl:1513"
START = datetime(2026, 12, 6, 5, tzinfo=timezone.utc)
END = datetime(2026, 12, 6, 6, tzinfo=timezone.utc)


def baseline():
    from overlay.ci.q1_baseline import load
    return load("ac", OVERLAY / "inventories/sapl/ac")[KEY]


def test_sampled_law_binds_reviewed_annex_and_collector_request():
    doc = baseline()
    assert doc["availability"] == "metadata_only"
    obs = verify_ac(KEY, doc, ARCHIVE, START, END)
    assert obs and obs["date"] == "1973-09-03"
    assert obs["retrieved_at"] == "2026-12-06T05:20:53.155717+00:00"
    assert obs["body_sha256"].startswith("b4adc73f")


@pytest.mark.parametrize("field,value", [("date", "1973-09-04"), ("number", "503")])
def test_ac_rejects_conflicting_baseline_identity(field, value):
    with pytest.raises(ValueError):
        verify_ac(KEY, dict(baseline(), **{field:value}), ARCHIVE, START, END)


def test_ac_rejects_unbound_text_and_out_of_window(tmp_path):
    archive = tmp_path / "copy"
    shutil.copytree(ARCHIVE, archive)
    receipt = archive / "ac/1513.json"
    row = json.loads(receipt.read_bytes())
    row["text"] += " altered transcription"
    receipt.write_text(json.dumps(row))
    with pytest.raises(ValueError):
        verify_ac(KEY, baseline(), archive, START, END)
    with pytest.raises(ValueError):
        verify_ac(KEY, baseline(), ARCHIVE, END, END)


def test_ac_signed_original_can_supply_a_missing_catalogue_date():
    doc = baseline()
    doc.update(date=None, publisher_record=dict(doc["publisher_record"], data=None))
    assert verify_ac(KEY, doc, ARCHIVE, START, END)["date"] == "1973-09-03"


def test_ac_requires_the_independent_request_event(tmp_path):
    archive = tmp_path / "copy"
    shutil.copytree(ARCHIVE, archive)
    path = archive / "ac/1513.json"
    evidence = json.loads(path.read_bytes())
    evidence["request"]["started"] += 1
    path.write_text(json.dumps(evidence))
    with pytest.raises(ValueError, match="request"):
        verify_ac(KEY, baseline(), archive, START, END)


def test_snapshot_exports_only_selected_completed_observations(tmp_path):
    from hashlib import sha256
    from overlay.ci.q1_ac_observation import snapshot

    data = json.loads((ARCHIVE / "ac/1513.json").read_bytes())
    original = data["receipt"]
    digest = original["sha256"]
    collector = tmp_path / "collector"
    for name in ("receipts", "responses", "blobs"):
        (collector / name).mkdir(parents=True)
    (collector / "receipts/1513.json").write_text(json.dumps(original))
    url_key = sha256(original["url"].encode()).hexdigest()
    (collector / "responses" / (url_key + ".json")).write_text(json.dumps(data["response"]))
    shutil.copyfile(ARCHIVE / "ac" / digest, collector / "blobs" / digest)
    (collector / "requests.jsonl").write_text(json.dumps(data["request"]) + "\n")
    queue = [dict(row=baseline()["publisher_record"], page=data["page"], page_sha256=data["page_sha256"])]
    queue_data = json.dumps(queue).encode()
    results = [dict(id=1513, bucket="full_text", sha256=digest, text=data["text"],
                    receipt=original, page_sha256=data["page_sha256"],
                    evidence={"visual_review": data["visual_review"]}),
               dict(id=1, bucket="metadata_only")]
    results_data = "".join(json.dumps(row) + "\n" for row in results).encode()
    (collector / "queue.json").write_bytes(queue_data)
    (collector / "results.jsonl").write_bytes(results_data)
    (collector / "progress.json").write_text(json.dumps(dict(
        queue_sha256=sha256(queue_data).hexdigest(), results_sha256=sha256(results_data).hexdigest())))
    out = tmp_path / "snapshot"
    assert snapshot(collector, out, [KEY], START, END) == 1
    assert (out / "ac/1513.json").read_bytes() == (ARCHIVE / "ac/1513.json").read_bytes()
    with pytest.raises(FileExistsError):
        snapshot(collector, out, [KEY], START, END)
    assert snapshot(collector, tmp_path / "empty", [], START, END) == 0


@pytest.mark.parametrize("field,value", [("finished", float("nan")), ("content_type", "text/html")])
def test_rejects_invalid_doc_transport_receipts(tmp_path, field, value):
    archive = tmp_path / "copy"
    shutil.copytree(ARCHIVE, archive)
    path = archive / "ac/1513.json"
    item = json.loads(path.read_bytes())
    for part in ("receipt", "response"):
        item[part][field] = value
    path.write_text(json.dumps(item))
    with pytest.raises(ValueError):
        verify_ac(KEY, baseline(), archive, START, END)
