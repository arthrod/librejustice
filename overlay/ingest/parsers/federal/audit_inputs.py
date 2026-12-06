"""Load the F4 frozen frame and original publisher bytes, without running the parser."""
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[4]
PILOT = ROOT / "overlay/inventories/federal/pilot"
SEED = b"librejustice/673/f4/v1\0"


def ranked_ids(identifiers):
    """Rank solely on the canonical act identifier, with a stable tie-break."""
    return sorted(identifiers, key=lambda urn: (sha256(SEED + urn.encode("utf-8")).digest(), urn))


def _verified_rows(path, expected_digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected_digest:
        raise ValueError(f"Frozen input digest mismatch: {path.name}")
    rows = {}
    for line in raw.splitlines():
        row = json.loads(line)
        if row["id"] in rows:
            raise ValueError(f"Duplicate {path.name} identifier: {row['id']}")
        rows[row["id"]] = row
    return rows


def load_sample(replay_dir: Path, *, pins=None) -> list[tuple[dict, dict]]:
    """Bind the committed draw to the actual pinned 790 candidate and ledger rows."""
    if pins is None:
        pins = json.loads((PILOT / "summary.json").read_bytes())["sha256"]
    candidates = _verified_rows(replay_dir / "federal.jsonl", pins["federal.jsonl"])
    ledger = _verified_rows(replay_dir / "ledger.jsonl", pins["ledger.jsonl"])
    if len(candidates) != 790 or candidates.keys() != ledger.keys():
        raise ValueError("Candidate and ledger must have the same 790 distinct act IDs")
    sample = ranked_ids(candidates)[:400]
    if sample != (PILOT / "f4/sample.txt").read_text(encoding="utf-8").splitlines():
        raise ValueError("Frozen selection disagrees with recalculated SHA-256 rank")
    return [(candidates[urn], ledger[urn]) for urn in sample]


def read_capture(edition: dict, archive: Path) -> bytes:
    """Read original bytes for one ledger edition and verify its published SHA-256."""
    collection = edition["capture"]["collection"]
    name = edition["capture"]["file"]
    if collection == "pilot":
        raw = (archive / name).read_bytes()
    elif collection == "fixture":
        raw = (ROOT / name).read_bytes()
    elif collection == "f2":
        with ZipFile(PILOT.parent / "senate/acquisition-captures.zip") as captures:
            try:
                raw = captures.read(name)
            except KeyError as error:
                raise FileNotFoundError(name) from error
    else:
        raise ValueError(f"Unknown capture collection: {collection}")
    if sha256(raw).hexdigest() != edition["sha256"]:
        raise ValueError(f"Publication digest mismatch: {name}")
    return raw
