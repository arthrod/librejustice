"""Check completed request timestamps and inventory order using only local receipts."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from .ac_queue import draw
from .acquire_ac import ORIGIN, source_url
from .inventory import save


def audit(root):
    queue, binding = draw()
    bootstrap = []
    for name in ("robots", "home"):
        path = root / "bootstrap" / name
        if path.exists():
            record = json.loads(path.with_suffix(".json").read_bytes())
            if sha256(path.read_bytes()).hexdigest() != record["sha256"]:
                raise ValueError("initial publisher observation digest mismatch")
            bootstrap.append(record)
    events = bootstrap.copy()
    log = root / "requests.jsonl"
    if log.is_file():
        events.extend(json.loads(line) for line in log.read_text().splitlines())
    gaps = []
    for previous, event in zip(events, events[1:]):
        gap = event["started"] - previous["finished"]
        if gap < 60:
            raise ValueError("publisher requests less than 60 seconds apart")
        gaps.append(gap)
    for event in events:
        if event["finished"] < event["started"] or not event["url"].startswith(ORIGIN + "/"):
            raise ValueError("invalid publisher request interval or origin")
    expected = [(entry["row"]["id"], source_url(entry["row"])) for entry in json.loads(queue)]
    expected = [(uid, url) for uid, url in expected if url]
    source_urls = {url for _, url in expected}
    policy_urls = {ORIGIN + "/", ORIGIN + "/robots.txt"}
    current = root / "policy" / "current.json"
    if current.exists():
        policy_urls.update(json.loads(current.read_bytes())["links"])
    unexpected = {e["url"] for e in events} - source_urls - policy_urls
    if unexpected:
        raise ValueError(f"unrecognized publisher requests: {sorted(unexpected)}")
    observed = [event["url"] for event in events if event["url"] in source_urls]
    if observed != [url for _, url in expected[:len(observed)]]:
        raise ValueError("request trace differs from frozen Q2-first order")
    return dict(queue_sha256=binding["queue_sha256"], completed_requests=len(events),
                inventory_source_requests=len(observed),
                q2_requested_ids=[uid for uid, _ in expected[:len(observed)] if uid in binding["ids"]],
                minimum_seconds_after_response=min(gaps, default=None),
                http_status=dict(Counter(str(e.get("http_status", e.get("status"))) for e in events)),
                first_started=events[0]["started"] if events else None,
                last_finished=events[-1]["finished"] if events else None)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args().root
    result = audit(root)
    save(root / "request-audit.json", result)
    print(json.dumps(result))
