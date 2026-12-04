"""Reproduce a reviewed legal excerpt from immutable original gazette PDF coordinates."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import subprocess


@lru_cache(maxsize=1)
def regions():
    return json.loads(Path(__file__).with_name("reviewed-gazette-regions.json").read_text())


def metadata(act_id, source_sha):
    region = regions().get(str(act_id))
    return region if region and region["source_sha256"] == source_sha else None


def extract_record(raw, record):
    sha = hashlib.sha256(raw).hexdigest()
    region = metadata(record.get("idNorma"), sha)
    if not region or any(str(record.get(k, "")) != v for k, v in region["identity"].items()):
        return None
    x, y, width, height = map(str, region["rectangle_points"])
    page = str(region["page"])
    cmd = ["pdftotext", "-f", page, "-l", page, "-r", "72", "-x", x, "-y", y, "-W", width,
           "-H", height, "-layout", "-nopgbrk", "-", "-"]
    result = subprocess.run(cmd, input=raw, capture_output=True, timeout=90)
    if result.returncode or hashlib.sha256(result.stdout).hexdigest() != region["layout_sha256"]:
        return None
    text = result.stdout.decode("utf-8")
    for original, restored, expected_count in region.get("spacing_corrections", []):
        if text.count(original) != expected_count:
            return None
        text = text.replace(original, restored)
    return text if hashlib.sha256(text.encode()).hexdigest() == region["text_sha256"] else None
