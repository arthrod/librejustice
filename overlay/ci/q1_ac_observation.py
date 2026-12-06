"""Offline replay of visually reviewed Acre originals captured by the issue 645 collector.

The review ledger is taken from 0c2cdd1 (ac_reviewed/reviews.json). Each review
pins a raw document, a complete transcript and the signed act identity. Other
collector results require their own reviewed binding before this importer can
count them. The collector's request trace attests to a separate network request.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from overlay.ci.q1_compare_text import text_hash

PREFIX = "urn:jl:ac_estadual:sapl:"
REVIEWS = Path(__file__).resolve().parents[1] / "verification/q1-651/ac-text-reviews.json"


def _digest(data):
    return sha256(data).hexdigest()


def _verify(uid, item, body, reviews, since, until):
    receipt, response, request = (item[k] for k in ("receipt", "response", "request"))
    digest = _digest(body)
    review = reviews.get(digest)
    if not review:
        raise ValueError("unknown Acre reviewed body")
    inventory, visual = review["inventory"], review["review"]
    if inventory["id"] != uid or receipt["id"] != uid or receipt["status"] != "captured":
        raise ValueError("wrong Acre publisher identity")
    url = inventory["texto_integral"].replace("http://", "https://", 1)
    expected = {k: v for k, v in receipt.items() if k not in {"id", "status"}}
    if (response != expected or response["url"] != url or response["http_status"] != 200
            or response["sha256"] != digest or response["bytes"] != len(body)
            or response["content_type"] != "application/msword" or not isfinite(response["finished"])
            or request["url"] != url or request["http_status"] != 200
            or request["started"] != response["started"]):
        raise ValueError("Acre request, response, original bytes and capture disagree")
    stamp = datetime.fromisoformat(response["fetched_at"])
    started = datetime.fromtimestamp(request["started"], timezone.utc)
    finished = datetime.fromtimestamp(request["finished"], timezone.utc)
    if (stamp.utcoffset() is None or not since <= started < stamp <= finished <= until
            or finished > datetime.now(timezone.utc) or abs(stamp.timestamp() - response["finished"]) > 1e-6):
        raise ValueError("Acre request outside dated observation window")
    if (item["visual_review"] != visual or _digest(item["text"].encode()) != visual["text_sha256"]
            or visual["heading"] not in item["text"]):
        raise ValueError("Acre transcript differs from review of this original body")
    return dict(url=url, retrieved_at=stamp.isoformat(), body_sha256=digest,
                date=inventory["data"], normalized_sha256=text_hash(item["text"]),
                reviewed_text_sha256=visual["text_sha256"], edition="publisher original",
                method="issue 645 independent HTTP request and reviewed transcription")


def snapshot(collector: Path, archive: Path, selected_ids, since, until):
    """Copy completed reviewed observations in the selected cohort into a new archive."""
    if archive.exists():
        raise FileExistsError(archive)
    selected = set(selected_ids)
    reviews = json.loads(REVIEWS.read_bytes())
    # The collector replaces progress and results independently. Read only a
    # coherent generation and leave the running process and its lock untouched.
    for _ in range(3):
        progress = json.loads((collector / "progress.json").read_bytes())
        results = (collector / "results.jsonl").read_bytes()
        if _digest(results) == progress["results_sha256"]:
            break
    else:
        raise ValueError("Acre collector generation changed during snapshot")
    queue = (collector / "queue.json").read_bytes()
    if _digest(queue) != progress["queue_sha256"]:
        raise ValueError("Acre collector queue disagrees with progress receipt")
    entries = {v["row"]["id"]: v for v in json.loads(queue)}
    requests = []
    with (collector / "requests.jsonl").open("rb") as stream:
        for line in stream:
            if line.endswith(b"\n"):
                requests.append(json.loads(line))
    archive.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with TemporaryDirectory(dir=archive.parent) as temp:
        target = Path(temp) / "archive"
        state = target / "ac"
        state.mkdir(parents=True)
        for result in map(json.loads, results.splitlines()):
            uid = result["id"]
            if PREFIX + str(uid) not in selected or result["bucket"] != "full_text":
                continue
            digest = result.get("sha256")
            if digest not in reviews:
                continue
            row = entries[uid]
            expected = reviews[digest]["inventory"]
            if any(row["row"].get(k) != v for k, v in expected.items() if k != "data"):
                raise ValueError("Acre queue differs from reviewed law")
            if row["row"].get("data") not in (None, "", expected["data"]):
                raise ValueError("Acre queue date conflicts with signed original")
            receipt = json.loads((collector / "receipts" / f"{uid}.json").read_bytes())
            if result["receipt"] != receipt or result["page_sha256"] != row["page_sha256"]:
                raise ValueError("Acre collector result conflicts with capture")
            stamp = datetime.fromisoformat(receipt["fetched_at"])
            if not since <= stamp <= until:
                continue
            url = receipt["url"]
            response = json.loads((collector / "responses" / (_digest(url.encode()) + ".json")).read_bytes())
            events = [r for r in requests if r["url"] == url and r["started"] == receipt["started"]]
            if len(events) != 1:
                raise ValueError("missing or ambiguous Acre network event")
            item = dict(request=events[0], receipt=receipt, response=response,
                        text=result["text"], page_sha256=row["page_sha256"], page=row["page"],
                        visual_review=result["evidence"]["visual_review"])
            body = (collector / "blobs" / digest).read_bytes()
            _verify(uid, item, body, reviews, since, until)
            (state / f"{uid}.json").write_text(json.dumps(item, ensure_ascii=False, indent=2) + "\n")
            (state / digest).write_bytes(body)
            count += 1
        target.rename(archive)
    return count


def verify_ac(key, doc, archive, since, until):
    """Rebind a completed archive observation to the frozen SAPL metadata record."""
    if not key.startswith(PREFIX) or not key.removeprefix(PREFIX).isascii() or not key.removeprefix(PREFIX).isdigit():
        raise ValueError("invalid Acre publisher ID")
    uid = int(key.removeprefix(PREFIX))
    path = archive / "ac" / f"{uid}.json"
    if not path.is_file():
        return None
    try:
        raw = path.read_bytes()
        item = json.loads(raw)
        reviews = json.loads(REVIEWS.read_bytes())
        digest = item["receipt"]["sha256"]
        if digest not in reviews:
            raise ValueError("unknown Acre original digest")
        identity = reviews[digest]["inventory"]
        page = doc["inventory_page"]
        row = doc["publisher_record"]
        if (doc["id"] != key or doc["source_id"] != "ac_estadual"
                or doc["number"] != identity["numero"] or doc["year"] != identity["ano"]
                or page["sha256"] != item["page_sha256"] or page["number"] != item["page"]
                or doc.get("date") not in (None, "", identity["data"])
                or row.get("data") not in (None, "", identity["data"])
                or any(row.get(k) != v for k, v in identity.items() if k != "data")):
            raise ValueError("Acre observation conflicts with frozen publisher identity")
        observation = _verify(uid, item, (path.parent / digest).read_bytes(), reviews, since, until)
        if doc["availability"] == "full_text":
            earlier = datetime.fromisoformat(doc["capture"]["retrieved_at"])
            if earlier.utcoffset() is None or not earlier.timestamp() < item["request"]["started"]:
                raise ValueError("Acre observation must postdate the historical text")
        return dict(observation, receipt_sha256=_digest(raw))
    except (KeyError, IndexError, OSError, TypeError, OverflowError) as exc:
        raise ValueError("incomplete Acre observation") from exc
