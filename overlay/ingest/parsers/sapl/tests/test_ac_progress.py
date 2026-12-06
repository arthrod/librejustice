from hashlib import sha256
import json

import pytest

from overlay.ingest.parsers.sapl import ac_progress
from overlay.ingest.parsers.sapl.ac_queue import draw
from overlay.ingest.parsers.sapl.acquire_ac import source_url
from overlay.ingest.parsers.sapl.inventory import save


def test_progress_reconciles_missing_file_and_pending_ids_offline(tmp_path):
    queue, binding = draw()
    (tmp_path / "queue.json").write_bytes(queue)
    save(tmp_path / "draw.json", binding)
    row = json.loads(queue)[0]["row"]
    url = source_url(row)
    data = b"unavailable"
    digest = sha256(data).hexdigest()
    (tmp_path / "blobs").mkdir()
    (tmp_path / "blobs" / digest).write_bytes(data)
    response = dict(url=url, bytes=len(data), sha256=digest, http_status=404)
    save(tmp_path / "responses" / (sha256(url.encode()).hexdigest() + ".json"), response)
    receipt = tmp_path / "receipts" / f"{row['id']}.json"
    save(receipt, dict(response, id=row["id"], status="not_found"))

    report = ac_progress.progress(tmp_path)
    assert report["buckets"] == {"failed": 1, "metadata_only": 2365, "full_text": 0}
    assert report["acquisition"] == {"pending": 2365, "not_found": 1}

    save(receipt, dict(response, id=row["id"], status="captured"))
    with pytest.raises(ValueError, match="status mismatch"):
        ac_progress.progress(tmp_path)
