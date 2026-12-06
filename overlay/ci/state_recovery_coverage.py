"""Audit an isolated Tier A recovery against the exact frozen denominator."""
import hashlib
from itertools import zip_longest
import json
from pathlib import Path

from overlay.ci.alesp_sample import inventory_rows
from overlay.ci.full_content import STATE_INVENTORY, content_gap
from overlay.ci.state_tier_coverage import reconcile


def _measure(path, inventory):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        def records():
            for line in stream:
                digest.update(line)
                yield json.loads(line)
        tiers = reconcile(inventory, records())
    return {"sha256": digest.hexdigest(), "tiers": tiers}


def audit_candidate(baseline: Path, candidate: Path, verified: dict[str, str],
                    inventory_dir: Path = STATE_INVENTORY) -> dict:
    """Require byte preservation outside verified promotions, then recount both files.

    The caller supplies the SHA-256 of each accepted JSONL line, including its
    newline, after checking the capture bytes and law against the frozen XML.
    """
    summary, rows = inventory_rows(inventory_dir)
    inventory = {key: tier for key, tier, _, _ in rows}
    if (not inventory or len(rows) != len(inventory) or len(inventory) != summary["inventory_count"]
            or any(not key for key in inventory)):
        raise ValueError("Invalid frozen ALESP denominator")

    baseline_digest = hashlib.sha256()
    candidate_digest = hashlib.sha256()
    changes = set()
    identity = ("id_norma", "id", "source_id", "jurisdiction", "doc_type", "date", "number")
    with baseline.open("rb") as before, candidate.open("rb") as after:
        for old_line, new_line in zip_longest(before, after):
            if old_line is None or new_line is None:
                raise ValueError("Candidate row count changed")
            baseline_digest.update(old_line)
            candidate_digest.update(new_line)
            if old_line == new_line:
                continue
            old, new = json.loads(old_line), json.loads(new_line)
            key = str(old.get("id_norma", ""))
            if (inventory.get(key) != "A" or any(old.get(k) != new.get(k) for k in identity)
                    or new.get("source_id") != "sp_estadual"):
                raise ValueError(f"Unexpected tier or changed identity for {key}")
            if content_gap(old) is None or content_gap(new) is not None:
                raise ValueError(f"Changed row {key} is not a full-text recovery")
            if verified.get(key) != hashlib.sha256(new_line).hexdigest():
                raise ValueError(f"Row {key} lacks matching verification evidence")
            changes.add(key)
    if changes != verified.keys():
        raise ValueError("Verification ledger includes rows absent from candidate changes")
    prior = _measure(baseline, inventory)
    result = _measure(candidate, inventory)
    if prior["sha256"] != baseline_digest.hexdigest() or result["sha256"] != candidate_digest.hexdigest():
        raise ValueError("Snapshot changed during coverage audit")
    return {"inventory_sha256": summary["sha256"], "baseline": prior, "candidate": result,
            "verified_gain_ids": sorted(changes)}
