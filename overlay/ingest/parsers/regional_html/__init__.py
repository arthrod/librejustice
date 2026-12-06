"""Replay the surveyed state HTML samples through the state ingestion contract."""

import gzip
import json
import zlib
from importlib import import_module
from pathlib import Path

from overlay.ingest.core.runner import (
    MANIFESTS_DIR,
    REPO_ROOT,
    FailedRecord,
    InventoryResult,
)
from overlay.ingest.core.state_adapter import Act, StateCapture


class RegionalHtmlAdapter:
    def __init__(self, raw_input, manifest, *, indexed_act=None):
        self.raw_input = raw_input
        self.manifest = manifest
        source_id = manifest["source_id"]
        uf = source_id.removesuffix("_estadual")
        if (
            uf not in {"ap", "ba", "df", "mg", "ms", "pb", "sc"}
            or source_id != f"{uf}_estadual"
        ):
            raise ValueError(f"Unsupported regional HTML source {source_id}")
        survey = json.loads((MANIFESTS_DIR / "state-sources.json").read_bytes())
        (row,) = (row for row in survey if row["uf"] == uf.upper())
        self.sample = row["sample"] if indexed_act is None else indexed_act
        publisher_urls = {self.sample["url"]}
        if uf == "mg":
            from .mg import CHRONOLOGICAL_URL
            publisher_urls.update((row["partial_inventory"]["url"], CHRONOLOGICAL_URL))
        if manifest["jurisdiction"] != f"br.{uf}.estadual" or manifest["url"] not in publisher_urls:
            raise ValueError("State manifest and surveyed publisher disagree")
        self.extract = import_module(f"{__name__}.{uf}").extract

    def fetch(self, act: Act) -> StateCapture:
        raw = self.raw_input
        if raw == act["url"]:
            raw = REPO_ROOT / act["path"]
        if isinstance(raw, Path):
            raw = raw.read_bytes()
        if not isinstance(raw, bytes):
            raise TypeError("Expected a frozen capture or the surveyed source URL")
        if raw.startswith(b"\x1f\x8b"):
            raw = gzip.decompress(raw)
        return StateCapture(act, act["url"], raw, act["fetched_at"])

    def status(self, act: Act) -> str:
        # The survey has no verified act-level status for these samples.
        return "unknown"

    def parse(self, capture: StateCapture) -> Act:
        act = self.sample
        if (
            capture.act != act
            or capture.url != act["url"]
            or capture.fetched_at != act["fetched_at"]
        ):
            raise ValueError("HTML capture provenance differs from the frozen survey")
        digest = capture.sha256
        if digest != act["sha256"]:
            raise ValueError("HTML capture SHA-256 differs from the frozen survey")
        fields = self.extract(capture.content)
        manifest = self.manifest
        source = manifest["source_id"]
        uid = f"urn:jl:{source}:lei:{fields['date']};{fields['number']}"
        if (
            ([uid] != manifest["core_set"] if "id" not in act else uid != act["id"])
            or act.get("law_date", fields["date"]) != fields["date"]
        ):
            raise ValueError("Extracted law identity disagrees with the frozen sample")
        consolidated = fields.get("consolidated", False)
        if not (fields["text"].strip() and fields["articles"]):
            raise ValueError("Full text requires a law body and articles")
        role = "consolidated_text" if consolidated else "original_text"
        publication = act.get("publication_date") or act.get("published_on")
        return {
            "title": act["title"],
            **({"publication_date": publication} if publication else {}),
            **fields,
            "id": uid,
            "source_id": source,
            "jurisdiction": manifest["jurisdiction"],
            "doc_type": "lei",
            "status": self.status(act),
            "consolidated": consolidated,
            "availability": "full_text",
            "licence": manifest["licence_note"],
            "source_url": capture.url,
            "fetched_at": capture.fetched_at,
            "capture": {
                "role": role,
                "media_type": "text/html",
                "sha256": digest,
                "retrieved_at": capture.fetched_at,
            },
            "schema_version": manifest["schema_version"],
        }

    def inventory(self) -> InventoryResult:
        try:
            document = self.parse(self.fetch(self.sample))
        except (OSError, EOFError, TypeError, ValueError, zlib.error) as exc:
            failure = FailedRecord(
                self.manifest["core_set"][0], str(exc), self.sample["url"], fatal=True
            )
            return InventoryResult(1, (), failures=(failure,))
        return InventoryResult(1, (document,))


def parse_inventory(raw_input, manifest):
    return RegionalHtmlAdapter(raw_input, manifest).inventory()


def parse(raw_input, manifest):
    result = parse_inventory(raw_input, manifest)
    for failure in result.failures:
        raise ValueError(failure.error)
    yield from result.documents
