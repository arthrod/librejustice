"""Measure edition, article and provenance changes between two federal pilot stores."""

from collections import Counter
import hashlib
import json
import re

from .senate_inventory import tier


def _digest(data):
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _articles_by_number(articles):
    occurrences = Counter()
    result = {}
    for article in articles:
        number = article["number"]
        occurrences[number] += 1
        result[number, occurrences[number]] = article
    return result


def _snapshot(doc):
    articles = doc["articles"]
    capture = doc.get("capture") or {}
    # This flag measures fields present. The replay separately authenticates source bytes.
    publication_provenance = bool(
        doc.get("source_url") and re.fullmatch("[0-9a-f]{64}", capture.get("sha256", ""))
        and capture.get("media_type") and capture.get("role") in {"original_text", "consolidated_text"}
    )
    return {
        "availability": doc["availability"],
        "article_count": len(articles),
        "nonempty_articles": sum(bool(a.get("text", "").strip()) for a in articles),
        "verified_history_articles": sum(a.get("history") == "verified" for a in articles),
        "article_versions": sum(len(a.get("versions", [])) for a in articles),
        "articles_sha256": _digest(json.dumps(articles, sort_keys=True, ensure_ascii=False, separators=(",", ":"))),
        "text_sha256": _digest(doc["text"]),
        "text_characters": len(doc["text"]),
        "consolidated": doc.get("consolidated"),
        "source_url": doc.get("source_url"),
        "capture_role": capture.get("role"),
        "capture_sha256": capture.get("sha256"),
        "publication_provenance": publication_provenance,
    }


def compare_record(baseline, candidate, senate_type):
    """Compare the primary edition by canonical identity, retaining its discovery alias."""
    if baseline["id"] != candidate["id"]:
        raise ValueError("Baseline and candidate identity differ")
    if not senate_type or not senate_type.strip():
        raise ValueError("Missing publisher type for tier classification")
    before = _articles_by_number(baseline["articles"])
    after = _articles_by_number(candidate["articles"])
    shared = before.keys() & after.keys()
    annotations = ("history", "versions")
    provenance = ("source_sha256", "source_url", "transcription_sha256")
    differences = {
        "added": [list(k) for k in after if k not in before],
        "removed": [list(k) for k in before if k not in after],
        "order_changed": [k for k in before if k in shared] != [k for k in after if k in shared],
        "unchanged": sum(before[k] == after[k] for k in shared),
    }
    for field, attrs in [
        ("text_changed", ("text",)), ("annotation_changed", annotations),
        ("title_path_changed", ("title_path",)), ("provenance_changed", provenance),
    ]:
        differences[field] = [
            list(k) for k in before if k in shared and any(before[k].get(a) != after[k].get(a) for a in attrs)
        ]
    return {
        "id": baseline["id"],
        "origin_id": baseline.get("discovery", {}).get("id", baseline["id"]),
        "tier": tier(senate_type),
        "senate_type": senate_type,
        "baseline": _snapshot(baseline),
        "candidate": _snapshot(candidate),
        "articles": differences,
        "provenance_changed": [
            key for key in ("source_url", "capture", "discovery")
            if baseline.get(key) != candidate.get(key)
        ],
    }


def _summarize(rows):
    transitions = Counter()
    total = {"acts": len(rows)}
    for side in ("baseline", "candidate"):
        snapshots = [row[side] for row in rows]
        total[f"{side}_availability"] = dict(sorted(Counter(s["availability"] for s in snapshots).items()))
        for field, metric in (
            ("articles", "article_count"), ("nonempty_articles", "nonempty_articles"),
            ("verified_history_articles", "verified_history_articles"), ("article_versions", "article_versions"),
            ("with_publication_provenance", "publication_provenance"),
        ):
            total[f"{side}_{field}"] = sum(s[metric] for s in snapshots)
    for row in rows:
        transitions[(row["baseline"]["availability"], row["candidate"]["availability"])] += 1
    total.update(
        transitions={f"{a}->{b}": n for (a, b), n in sorted(transitions.items())},
        promotions=sum(n for (a, b), n in transitions.items() if a != "full_text" and b == "full_text"),
        demotions=sum(n for (a, b), n in transitions.items() if a == "full_text" and b != "full_text"),
        candidate_with_partial_articles=sum(
            r["candidate"]["availability"] != "full_text" and r["candidate"]["nonempty_articles"] > 0 for r in rows
        ),
        acts_with_changed_provenance=sum(bool(r["provenance_changed"]) for r in rows),
        acts_with_changed_text=sum(r["baseline"]["text_sha256"] != r["candidate"]["text_sha256"] for r in rows),
    )
    for field in ("added", "removed", "text_changed", "annotation_changed", "provenance_changed", "title_path_changed"):
        total[f"articles_{field}"] = sum(len(r["articles"][field]) for r in rows)
        total[f"acts_with_articles_{field}"] = sum(bool(r["articles"][field]) for r in rows)
    return total


def summarize_comparisons(rows):
    """Count transitions, including gains and losses that cancel out in a net total."""
    rows = list(rows)
    for field in ("id", "origin_id"):
        if len({row[field] for row in rows}) != len(rows):
            raise ValueError(f"Duplicate comparison {field}")
    if any(row["tier"] not in {"A", "B", "C"} for row in rows):
        raise ValueError("Unrecognized legal tier")
    return {
        "all": _summarize(rows),
        "by_tier": {t: _summarize([r for r in rows if r["tier"] == t]) for t in "ABC"},
    }
