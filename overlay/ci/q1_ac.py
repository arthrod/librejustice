"""Verify the complete frozen Acre SAPL catalogue and expose its Q1 draw inputs."""
from hashlib import sha256
import json
from pathlib import Path

from overlay.ingest.parsers.sapl.inventory import inspect, page_url, state_tier


def load(root: Path):
    """Reconcile every publisher page, position and ID before exposing the population."""
    raw_manifest = (root / "manifest.json").read_bytes()
    manifest = json.loads(raw_manifest)
    if not manifest.get("sha256"):
        raise ValueError("Acre final manifest must include page hashes")
    report, records = inspect("ac", root, verify_origin=True)
    if report["status"] != "complete":
        raise ValueError("Incomplete Acre SAPL freeze: " + ", ".join(report["errors"]))
    if report["sha256"] != manifest["sha256"]:
        raise ValueError("Acre final manifest page hashes differ")

    rows = []
    anomalous_years = {}
    for identity, record in records.items():
        if record.get("link_detail_backend") != f"/norma/{identity}":
            raise ValueError(f"Acre record URL conflicts with publisher ID {identity}")
        key = f"urn:jl:ac_estadual:sapl:{identity}"
        year = record["ano"]
        decade = year // 10 * 10
        if len(str(year)) != 4:
            anomalous_years[key] = year
            decade = 0
        rows.append((key, state_tier(record), decade, str(record["tipo"])))
    scope = {
        "catalogue": "Complete frozen Acre SAPL NormaJuridica catalogue",
        "publisher_url": page_url("ac", 1),
        "manifest_sha256": sha256(raw_manifest).hexdigest(),
        "page_sha256": report["sha256"],
        "pages": report["total_pages"],
        "unique_ids": report["unique_ids"],
        "by_tier": dict(report["by_tier"]),
        "unknown_decade_publisher_years": anomalous_years,
    }
    return scope, rows
