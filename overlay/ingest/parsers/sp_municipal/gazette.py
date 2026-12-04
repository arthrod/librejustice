"""Recover a municipal publication whose Câmara catalogue points to a different decree."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory

from overlay.ingest.core.store import now_iso_utc
from overlay.ingest.parsers.sp_municipal import archive, parser

CASE = json.loads(Path(__file__).with_name("gazette_1940_dl61.json").read_text())


def originals(row, captures):
    if row["id"] != CASE["id"]:
        raise ValueError("Unexpected Gazette act")
    result = []
    for leaf in CASE["pages"]:
        url = leaf["source_url"]
        data = captures.read(url)
        if not data.startswith(b"%PDF-") or hashlib.sha256(data).hexdigest() != leaf["sha256"]:
            raise ValueError(f"Official Gazette leaf changed on printed page {leaf['page']}")
        result.append({**leaf, "bytes": len(data), "media_type": "application/pdf",
                       "title": f"{CASE['journal']}, p. {leaf['page']}",
                       "capture_path": str(captures.path(url).relative_to(captures.directory.parent))})
    archive.save_receipt(captures, "gazette_publications", {"id": row["id"], "gazette_pages": result})
    return result


def table_text(captures, leaf, top, bottom):
    version = subprocess.check_output(["tesseract", "--version"], timeout=10).decode().splitlines()[0]
    recipe = f"gazette-por-4200-psm6-v1:{top}:{bottom}:{version}"
    digest = leaf["sha256"]
    directory = captures.directory.parent / "transcriptions" / digest[:2] / digest
    cache = directory / (hashlib.sha256(recipe.encode()).hexdigest() + ".txt.gz")
    if cache.exists():
        return gzip.decompress(cache.read_bytes()).decode()
    with TemporaryDirectory() as dirname:
        root = Path(dirname)
        pdf = root / "source.pdf"
        pdf.write_bytes(captures.read(leaf["source_url"]))
        y = round(4200 * top)
        height = round(4200 * bottom) - y
        subprocess.run(["pdftoppm", "-singlefile", "-scale-to", "4200", "-y", str(y), "-H", str(height),
                        "-gray", "-png", str(pdf), str(root / "region")], capture_output=True, check=True, timeout=120)
        data = subprocess.check_output(["tesseract", str(root / "region.png"), "stdout", "-l", "por", "--psm", "6",
                                       "-c", "preserve_interword_spaces=1"], stderr=subprocess.PIPE,
                                      env={**os.environ, "OMP_THREAD_LIMIT": "1"}, timeout=180)
    if len(data.split()) < 8:
        raise ValueError(f"No readable table text on printed page {leaf['page']}")
    directory.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=directory, delete=False) as temp:
        temp.write(gzip.compress(data, mtime=0))
    Path(temp.name).replace(cache)
    return data.decode()


def resolve(row, manifest, captures):
    leaves = originals(row, captures)
    by_page = {leaf["page"]: leaf for leaf in leaves}
    sections = [CASE["title"], CASE["preamble"]]
    articles = []
    for entry in CASE["articles"]:
        if chapter := entry.get("chapter"):
            sections.append(chapter)
        text = f"Artigo {entry['number']}.º — {entry['text']}"
        article = {"number": entry["number"], "text": text, "history": "unavailable"}
        if regions := entry.get("table_page_regions"):
            article["gazette_table_regions"] = [{"page": page, "top": top, "bottom": bottom} for page, top, bottom in regions]
            article["table_transcription_quality"] = "machine_transcription_unreviewed"
            tables = [table_text(captures, by_page[page], top, bottom) for page, top, bottom in regions]
            article["text"] += "\n" + "\n".join(tables)
        articles.append(article)
        sections.append(article["text"])
    sections.append(CASE["closing"])
    first = leaves[0]
    stamp = now_iso_utc()
    return {**row, "title": CASE["title"], "number": "61", "jurisdiction": parser.JURISDICTION,
            "text": "\n\n".join(sections), "articles": articles, "consolidated": False, "status": "unknown",
            "licence": manifest["licence_note"], "source_url": first["source_url"], "schema_version": "1.1.0",
            "availability": "full_text", "fetched_at": stamp, "publication_date": CASE["publication_date"],
            "prefeitura_inventory_url": row["source_url"], "capture_scope": "first_gazette_page",
            "gazette_pages": leaves, "transcription": {"method": "verified operative clauses and Portuguese table OCR",
                    "pages": len(leaves), "article_text_quality": "visually_checked_against_pinned_pages",
                    "table_quality": "machine_transcription_unreviewed"},
            "capture": {"media_type": "application/pdf", "role": "original_text", "sha256": first["sha256"], "retrieved_at": stamp}}
