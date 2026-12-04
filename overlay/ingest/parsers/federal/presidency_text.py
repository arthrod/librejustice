"""Extract page-delimited OCR separately from reviewed normative transcriptions."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile
from time import sleep

from .annex_text import extract
from .annexes import blob, digest


def transcribe(archive, asset, retry=False):
    sha = asset["sha256"]
    target = archive / "presidency-ocr" / (sha + ".json")
    if target.is_file():
        previous = json.loads(target.read_text())
        if "transcription" in previous or not retry:
            return previous
    raw = (archive / asset["capture_path"]).read_bytes()
    if digest(raw) != sha:
        raise ValueError("untrusted archived Presidency PDF")
    row = {"source_sha256": sha, "source_url": asset["source_url"], "method": "unreviewed_pdftotext_or_tesseract_por"}
    try:
        text = extract(raw, asset["media_type"])
        row["transcription"] = blob(archive, text.encode())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        row["error"] = str(exc)
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, mode="w", delete=False) as f:
        json.dump(row, f, ensure_ascii=False)
    Path(f.name).replace(target)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--retry", action="store_true")
    parser.add_argument("--follow", action="store_true", help="Watch for newly acquired Presidency PDFs")
    args = parser.parse_args()
    while True:
        scan(args)
        if not args.follow:
            return
        sleep(60)


def scan(args):
    assets = {}
    for receipt in (args.archive / "presidency").glob("*.json"):
        for item in json.loads(receipt.read_text())["assets"]:
            assets[item["sha256"]] = item
    # Publish small tables while longer trade agreements work through the queue.
    pending = sorted(assets.values(), key=lambda item: item["bytes"])
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(lambda a: transcribe(args.archive, a, args.retry), pending))


if __name__ == "__main__":
    main()
