"""Offline acquisition replay for Brazilian constitutional editions (issue 653)."""
import argparse
import gzip
import hashlib
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

INVENTORY = Path(__file__).resolve().parents[1] / "inventories" / "constitutions"
UNITS = "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split()


def artifact_bytes(folder: Path, evidence: dict) -> bytes:
    name = evidence["artifact"]
    if not name or Path(name).name != name:
        raise ValueError("Expected sibling artifact")
    data = (folder / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != evidence["artifact_sha256"]:
        raise ValueError(f"Artifact digest mismatch for {name}")
    return gzip.decompress(data) if name.endswith(".gz") else data


def verify_source(data: bytes, evidence: dict) -> None:
    if hashlib.sha256(data).hexdigest() != evidence["source_sha256"]:
        raise ValueError("Original source digest mismatch")


def replay(path: Path, source: Path | None = None) -> dict:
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
    data = artifact_bytes(path.parent, receipt)
    representation = receipt["representation"]
    scopes = {"publisher_html": "whole_file", "pdf_layout_text": "whole_file",
              "html_text": "organic_law_body", "pdf_page_excerpts": "selected_pages"}
    if scopes.get(representation) != receipt["retained_scope"]:
        raise ValueError("Invalid artifact representation or scope")
    if representation == "publisher_html":
        verify_source(data, receipt)
    if source is not None:
        verify_source(source.read_bytes(), receipt)
        if representation == "pdf_layout_text":
            extracted = subprocess.run(
                ["pdftotext", "-layout", "-enc", "UTF-8", str(source.resolve()), "-"],
                check=True, capture_output=True, timeout=120,
            ).stdout
            if extracted != data:
                raise ValueError("PDF extraction differs from the retained text")
    if witnesses := receipt.get("witnesses"):
        artifact_bytes(path.parent, witnesses)
    if archive := receipt.get("source_archive"):
        verify_source(artifact_bytes(path.parent, archive), receipt)
    if amendment := receipt.get("amendment_source"):
        verify_source(artifact_bytes(path.parent, amendment), amendment)
    text = data.decode("utf-8")
    if not text.strip():
        raise ValueError("Empty edition artifact")
    status = receipt.get("legal_status", "unknown")
    if status == "revoked":
        evidence = receipt.get("status_evidence")
        if uf != "SP" or not isinstance(evidence, str) or not evidence.strip():
            raise ValueError("Unsupported revocation")
        row_bytes = receipt["inventory_record_xml"].encode("utf-8")
        digest = hashlib.sha256()
        found = False
        tail = b""
        with gzip.open(INVENTORY.parent / "sp_estadual/normas.xml.gz", "rb") as inventory:
            while chunk := inventory.read(1024 * 1024):
                digest.update(chunk)
                window = tail + chunk
                found = found or row_bytes in window
                tail = window[-len(row_bytes):]
        if not found or digest.hexdigest() != receipt["inventory_sha256"]:
            raise ValueError("Revocation evidence differs from the frozen ALESP inventory")
        row = ET.fromstring(row_bytes)
        if row.findtext("idNorma") != receipt["id_norma"] or row.findtext("situacao") != "5":
            raise ValueError("Revocation differs from ALESP inventory row")
    elif status != "unknown":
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
    parser.add_argument("--source", type=Path, help="Also verify original publisher bytes")
    args = parser.parse_args()
    if args.source and not args.receipt:
        parser.error("--source requires an edition receipt")
    print(json.dumps(replay(args.receipt, args.source) if args.receipt else coverage(), ensure_ascii=False, indent=2))
