"""Replay original Acre captures locally and reconcile Tier A coverage."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from .ac_audit import audit
from .ac_identity import classify, fallback
from .ac_queue import draw
from .acquire_ac import source_url
from .inventory import atomic, save

BUCKETS = ("full_text", "metadata_only", "failed")


def replay(root):
    queue, binding = draw()
    if (root / "queue.json").read_bytes() != queue or json.loads((root / "draw.json").read_bytes()) != binding:
        raise ValueError("generation differs from the official Acre freeze")
    counts = Counter(dict.fromkeys(BUCKETS, 0))
    statuses = Counter()
    kinds = Counter()
    acts = []
    for entry in json.loads(queue):
        row = entry["row"]
        uid = row["id"]
        result = dict(id=uid, title=row["__str__"], inventory_page=entry["page"],
                      page_sha256=entry["page_sha256"], record_url="https://sapl.al.ac.leg.br"+row["link_detail_backend"],
                      source_url=row.get("texto_integral"), status="pending", bucket="metadata_only")
        path = root / "receipts" / f"{uid}.json"
        if path.is_file():
            receipt = json.loads(path.read_bytes())
            if receipt["id"] != uid:
                raise ValueError(f"Acre receipt ID mismatch: {uid}")
            status = receipt["status"]
            url = source_url(row)
            if receipt["url"] != url:
                raise ValueError(f"Acre receipt URL mismatch: {uid}")
            result["status"] = status
            if url:
                if status not in {"captured", "not_found"}:
                    raise ValueError(f"unexpected acquisition status: {uid}")
                bound = json.loads((root / "responses" / (sha256(url.encode()).hexdigest() + ".json")).read_bytes())
                if receipt != dict(bound, id=uid, status=status):
                    raise ValueError(f"Acre response does not match receipt: {uid}")
                expected_codes = {200} if status == "captured" else {404, 410}
                if receipt["http_status"] not in expected_codes:
                    raise ValueError(f"Acre receipt status mismatch: {uid}")
                digest = receipt["sha256"]
                if not re.fullmatch("[0-9a-f]{64}", digest):
                    raise ValueError(f"invalid Acre capture digest: {uid}")
                raw = root / "blobs" / digest
                if raw.stat().st_size != receipt["bytes"] or sha256(raw.read_bytes()).hexdigest() != digest:
                    raise ValueError(f"Acre capture bytes mismatch: {uid}")
            elif status != ("unsupported_url" if row.get("texto_integral") else "missing_url"):
                raise ValueError(f"invalid unlinked record: {uid}")
            if status == "captured":
                result.update(classify(row, raw))
                if result["sha256"] != digest:
                    raise ValueError(f"Acre classification digest mismatch: {uid}")
                result["receipt"] = receipt
                kinds[result["kind"]] += 1
            elif status == "not_found":
                result["bucket"] = "failed"
        if result["bucket"] not in BUCKETS:
            raise ValueError(f"unknown coverage bucket: {uid}")
        result["fallback"] = fallback(row, result)
        statuses[result["status"]] += 1
        counts[result["bucket"]] += 1
        acts.append(result)
    return acts, binding, counts, statuses, kinds


def progress(root):
    acts, binding, counts, statuses, kinds = replay(root)
    lines = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in acts).encode()
    atomic(root / "results.jsonl", lines)
    summary = dict(binding, buckets=dict(counts), acquisition=dict(statuses), source_kinds=dict(kinds),
                   results_sha256=sha256(lines).hexdigest(),
                   q2=[{k:v for k,v in item.items() if k not in {"text","receipt"}} for item in acts[:20]])
    if (root / "requests.jsonl").exists():
        summary["request_audit"] = audit(root)
    save(root / "progress.json", summary)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    report = progress(parser.parse_args().root)
    print(json.dumps({k:report[k] for k in ("acquisition","buckets","source_kinds")}))
