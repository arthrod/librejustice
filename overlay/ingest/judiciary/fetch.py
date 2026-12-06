"""Capture one publication date from STJ and the current CNJ court directory."""
import argparse
import hashlib
import json
import shutil
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from .replay import replay
from .stage import CNJ, stage

DATASET = "a2cd85cc-1391-4ebc-aeed-a45dd75a7987"
SITE = "https://dadosabertos.web.stj.jus.br"


def delivery_urls(resources, filename):
    urls = {r["url"] for r in resources if r["url"].startswith(f"{SITE}/dataset/{DATASET}/resource/")
            and r["url"].endswith("/download/" + filename)}
    if not urls:
        raise ValueError(f"{filename}: official resource missing")
    return sorted(urls)


def publication_contents(path, filename):
    """Compare document identities and contents independent of publisher ordering."""
    if filename.endswith(".zip"):
        with zipfile.ZipFile(path) as archive:
            records = {}
            for member in archive.infolist():
                if member.filename in records:
                    raise ValueError("Duplicate court text member")
                with archive.open(member) as stream:
                    records[member.filename] = hashlib.file_digest(stream, "sha256").hexdigest()
            return records
    records = {}
    for row in json.loads(path.read_bytes()):
        identifier = str(row["SeqDocumento"])
        if identifier in records:
            raise ValueError("Duplicate court listing")
        # Only this field is an unordered enumeration of STJ subject codes.
        if isinstance(row.get("assuntos"), str):
            row["assuntos"] = sorted(part.strip() for part in row["assuntos"].split(","))
        records[identifier] = row
    return records


def catalogue():
    with urlopen(f"{SITE}/api/3/action/package_show?id={DATASET}", timeout=60) as reply:
        return json.load(reply)["result"]["resources"]


def staged_files(bundle, metadata, texts, urls, output):
    stage(bundle / "tribunais.html", bundle / metadata, urls[metadata], output)
    with (output / "stj.jsonl").open("w", encoding="utf-8") as stream:
        replay(bundle / metadata, bundle / texts, urls[texts], output=stream)


def verify_existing(day, bundle, resources):
    """Verify raw receipts and reproduce every native import file before reusing a delivery."""
    stamp = day.strftime("%Y%m%d")
    metadata, texts = "metadados" + stamp + ".json", "textos" + stamp + ".zip"
    candidates = {name: delivery_urls(resources, name) for name in (metadata, texts)}
    candidates["tribunais.html"] = [CNJ]
    receipts = json.loads((bundle / "sources.json").read_bytes())
    urls = {name: receipts[name]["url"] for name in candidates}
    for name, url in urls.items():
        with (bundle / name).open("rb") as original:
            digest = hashlib.file_digest(original, "sha256").hexdigest()
        if url not in candidates[name] or receipts[name]["sha256"] != digest:
            raise ValueError(f"Official source receipt mismatch for {name}")
        for copy in receipts[name].get("equivalent_copies", []):
            alias = copy["url"]
            alternate = bundle / ("alternate-" + hashlib.sha256(alias.encode()).hexdigest())
            with alternate.open("rb") as stream:
                if alias not in candidates[name] or hashlib.file_digest(stream, "sha256").hexdigest() != copy["sha256"]:
                    raise ValueError(f"Alternate source receipt mismatch for {name}")
            if copy["sha256"] != digest and publication_contents(bundle / name, name) != publication_contents(alternate, name):
                raise ValueError(f"{name}: conflicting official copies")
    with TemporaryDirectory() as scratch:
        output = Path(scratch)
        staged_files(bundle, metadata, texts, urls, output)
        for name in ("cnj.csv", "stj.csv", "stj.jsonl"):
            with (bundle / name).open("rb") as stored, (output / name).open("rb") as rebuilt:
                if hashlib.file_digest(stored, "sha256").digest() != hashlib.file_digest(rebuilt, "sha256").digest():
                    raise ValueError(f"Archived import differs from official sources: {name}")


def capture(day, destination, resources=None):
    if destination.exists():
        raise FileExistsError(destination)
    stamp = day.strftime("%Y%m%d")
    if resources is None:
        resources = catalogue()
    metadata, texts = "metadados" + stamp + ".json", "textos" + stamp + ".zip"
    candidates = {name: delivery_urls(resources, name) for name in (metadata, texts)}
    candidates["tribunais.html"] = [CNJ]
    with TemporaryDirectory(dir=destination.parent) as temporary:
        bundle = Path(temporary) / "delivery"
        bundle.mkdir()
        evidence = {}
        urls = {name: matches[0] for name, matches in candidates.items()}
        for name, url in urls.items():
            with urlopen(url, timeout=90) as source, (bundle / name).open("wb") as out:
                shutil.copyfileobj(source, out)
            with (bundle / name).open("rb") as raw:
                evidence[name] = {"url": url, "sha256": hashlib.file_digest(raw, "sha256").hexdigest(),
                                  "retrieved_at": datetime.now(timezone.utc).isoformat()}
            for alias in candidates[name][1:]:
                alternate = bundle / ("alternate-" + hashlib.sha256(alias.encode()).hexdigest())
                with urlopen(alias, timeout=90) as other, alternate.open("wb") as output:
                    shutil.copyfileobj(other, output)
                with alternate.open("rb") as other:
                    alias_digest = hashlib.file_digest(other, "sha256").hexdigest()
                if alias_digest != evidence[name]["sha256"] and (
                        publication_contents(bundle / name, name) != publication_contents(alternate, name)):
                    raise ValueError(f"{name}: conflicting official copies at {url} and {alias}")
                evidence[name].setdefault("equivalent_copies", []).append({"url": alias, "sha256": alias_digest})
        staged_files(bundle, metadata, texts, urls, bundle)
        (bundle / "sources.json").write_text(json.dumps(evidence, indent=2) + "\n")
        bundle.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("day", type=date.fromisoformat)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    capture(args.day, args.destination)
