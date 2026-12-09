"""Pin sentinels.schema.json to the frozen 1.0.0 baseline.

The overlay contract window is additive-only: schema_version exists to let
consumers detect a future additive bump, not to accept arbitrary strings.
source-manifest and normalized-document get their enum in the am1 layer
(enum ["1.0.0", "1.1.0"]); this file pins the remaining schema, sentinels,
which would otherwise accept any non-empty version (gitar, PR #2 review).
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[3]
SENTINELS_SCHEMA_PATH = REPO_ROOT / "overlay" / "contracts" / "sentinels.schema.json"


def _load_schema() -> dict:
    with SENTINELS_SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _minimal_sentinels_doc(schema_version: str) -> dict:
    """Smallest document that satisfies every sentinels.schema.json rule
    other than the schema_version pin itself."""
    sentinel = {
        "id": "urn:lex:br;federal;lei:1990-09-11;8078",
        "source_id": "federal",
        "jurisdiction": "br.federal",
        "doc_type": "lei",
        "number": "8078",
        "date": "1990-09-11",
        "title": "Código de Defesa do Consumidor",
    }
    return {
        "schema_version": schema_version,
        "sentinels": [dict(sentinel) for _ in range(12)],
    }


def test_sentinels_rejects_unfrozen_schema_version() -> None:
    """A sentinels document whose only defect is a non-1.0.0 version
    (e.g. a pre-baseline "0.9") must be rejected by the frozen contract."""
    schema = _load_schema()
    doc = _minimal_sentinels_doc("0.9")
    try:
        jsonschema.validate(instance=doc, schema=schema)
    except jsonschema.ValidationError:
        return
    raise AssertionError(
        "sentinels.schema.json accepted schema_version '0.9': the frozen "
        "baseline is not pinned."
    )


def test_sentinels_accepts_frozen_schema_version() -> None:
    schema = _load_schema()
    doc = _minimal_sentinels_doc("1.0.0")
    jsonschema.validate(instance=doc, schema=schema)
