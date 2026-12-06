"""Offline acquisition replay for Brazilian constitutional editions (issue 653)."""
import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

INVENTORY = Path(__file__).resolve().parents[1] / "inventories" / "constitutions"
UNITS = "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split()


def replay(path: Path) -> dict:
    """Verify a frozen artifact and return edition-scoped source text and provenance."""
    receipt = json.loads(path.read_text(encoding="utf-8"))
    for field in ("publisher", "edition", "coverage"):
        if not isinstance(receipt[field], str) or not receipt[field].strip():
            raise ValueError(f"Missing {field} in {path}")
    uf = receipt["uf"]
    if uf not in UNITS or uf not in (path.parent.name, path.parent.parent.name):
        raise ValueError(f"Wrong jurisdiction for {path}")
    url = urlsplit(receipt["source_url"])
    if url.scheme not in ("https", "http") or not url.hostname:
        raise ValueError("Missing publisher URL")
    if not re.fullmatch("[0-9a-f]{64}", receipt["source_sha256"]):
        raise ValueError("Missing original source digest")
    artifact = receipt["artifact"]
    if not artifact or Path(artifact).name != artifact:
        raise ValueError("Expected sibling artifact")
    data = (path.parent / artifact).read_bytes()
    if hashlib.sha256(data).hexdigest() != receipt["artifact_sha256"]:
        raise ValueError(f"Artifact digest mismatch in {path}")
    if artifact.endswith(".gz"):
        data = gzip.decompress(data)
    text = data.decode("utf-8")
    if not text.strip():
        raise ValueError("Empty edition artifact")
    status = receipt.get("legal_status", "unknown")
    if status not in ("unknown", "revoked") or (status == "revoked" and not receipt.get("status_evidence")):
        raise ValueError("Unsupported legal status claim")
    return {**receipt, "jurisdiction": f"br.{uf.lower()}.estadual",
            "doc_type": "lei_organica" if uf == "DF" else "constituicao_estadual",
            "status": status, "text": text}


def coverage() -> list[dict]:
    editions = {uf: [] for uf in UNITS}
    for path in sorted(INVENTORY.rglob("receipt.json")):
        record = replay(path)
        record.pop("text")
        record["receipt"] = path.relative_to(INVENTORY).as_posix()
        editions[record["uf"]].append(record)
    return [{"uf": uf, "editions": rows, "acquisition": "retained" if rows else "missing",
             **({} if rows else {"reason": "No verified constitutional edition retained in this inventory."})}
            for uf, rows in sorted(editions.items())]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path, nargs="?", help="Replay one receipt including its text")
    args = parser.parse_args()
    print(json.dumps(replay(args.receipt) if args.receipt else coverage(), ensure_ascii=False, indent=2))
