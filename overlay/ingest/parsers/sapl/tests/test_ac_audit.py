import json

import pytest

from overlay.ingest.parsers.sapl.ac_audit import audit
from overlay.ingest.parsers.sapl.ac_queue import draw
from overlay.ingest.parsers.sapl.acquire_ac import ORIGIN, source_url


def test_offline_trace_detects_early_duplicate_and_unlisted_requests(tmp_path):
    first = source_url(json.loads(draw()[0])[0]["row"])
    log = tmp_path / "requests.jsonl"

    def trace(second, started):
        events = [dict(url=first, started=100, finished=110, http_status=200),
                  dict(url=second, started=started, finished=started + 1, http_status=200)]
        log.write_text("".join(json.dumps(event) + "\n" for event in events))

    trace(ORIGIN + "/", 169.9)
    with pytest.raises(ValueError, match="60 seconds"):
        audit(tmp_path)
    trace(first, 170)
    with pytest.raises(ValueError, match="order"):
        audit(tmp_path)
    trace(ORIGIN + "/unlisted", 170)
    with pytest.raises(ValueError, match="unrecognized"):
        audit(tmp_path)
    trace(ORIGIN + "/", 170)
    assert audit(tmp_path)["minimum_seconds_after_response"] == 60
