"""Replay official act publications against the F1 denominator, entirely offline."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from . import senate_inventory as f1
from .official_sources import (
    SENADO_PUB_URL, _decode_publication, _is_complete_html, extract_articles_from_html,
    parse_camara_html_document,
)

DATA = Path(__file__).resolve().parents[3] / "inventories/federal/senate"
# Linked from the official Câmara landing page captured in fixtures/raw/federal/sample.json.
CAMARA_ORIGINAL = {"549954": "https://www2.camara.leg.br/legin/fed/lei/1990/"
                   "lei-8078-11-setembro-1990-365086-publicacaooriginal-1-pl.html"}
BUCKETS = ("full_text", "metadata_only", "failed")


def inventory(generation):
    if generation:
        if not (generation / "inventory.json").is_file():
            raise ValueError("a completed F1 generation is required")
        settings = json.loads((generation / "generation.json").read_bytes())
        manifest = f1.freeze(generation, settings["start"], settings["end"], previous=settings["previous"])
        for info in manifest["years"].values():
            yield from f1.previous_rows(generation, info).values()
    else:
        manifest = json.loads((DATA / "summary.json").read_bytes())
        read = f1.with_annual_sample(None)
        for year, info in manifest["years"].items():
            rows, _ = f1.listing(read(info["url"]), int(year))
            yield from rows.values()


def version(raw, url, role, row, camara=False):
    html = _decode_publication(raw)
    if url not in CAMARA_ORIGINAL.values() and not _is_complete_html(html):
        raise ValueError("incomplete_html")
    if camara:
        doc = parse_camara_html_document(html, {}, source_url=url)
        if (doc["number"], doc["date"]) != (row["number"], row["date"]):
            raise ValueError("publication_identity_mismatch")
        if url in CAMARA_ORIGINAL.values():
            # The Câmara portal surrounds the statutory body with navigation.
            body = re.search(r'<div class="texto">(.*?)</div>', html, re.S)
            if not body or 'class="rodapeTexto"' not in html[body.end():]:
                raise ValueError("missing_camara_body")
            html = re.sub(r'(?:<br\s*/?>\s*){2,}', '</p><p>', body[1], flags=re.I)
    text, articles = extract_articles_from_html(html)
    if not articles or articles[0]["number"] != "1":
        raise ValueError("no_verified_article_body")
    return {"role": role, "url": url, "sha256": sha256(raw).hexdigest(),
            "text": text, "articles": articles}


def acquire(row, evidence, sources):
    result = {**row, "bucket": "metadata_only", "versions": [], "facsimiles": [],
              "reason": "detail_not_captured"}
    if evidence is None:
        return result
    result["detail_capture"] = evidence.get("detail_capture")
    pubs = evidence["publications"]
    result["facsimiles"] = sorted({p["urlPubOficial"] for p in pubs if p.get("urlPubOficial")})
    result["vides"] = evidence["vides"]
    result["publications"] = pubs
    result["reason"] = "official_text_not_captured"
    uid = row["senate_id"]
    candidates = []
    for pub in pubs:
        binary = pub.get("idBinario") or ""
        kind = pub.get("tipo")
        if kind == "PUB" and re.fullmatch(r"[0-9]+", binary) and (
            pub.get("mime") == "application/pdf" or str(pub.get("mime", "")).startswith("image/")
        ):
            link = SENADO_PUB_URL.format(doc_id=uid, id_binario=binary)
            if link not in result["facsimiles"]:
                result["facsimiles"].append(link)
            continue
        if kind not in {"PUB", "ATMVACD", "ATMVA"} or not re.fullmatch(r"[0-9]+", binary):
            continue
        candidates.append((f"senado_pub_{uid}_{binary}.html",
                           SENADO_PUB_URL.format(doc_id=uid, id_binario=binary),
                           "original" if kind == "PUB" else "compiled", kind == "ATMVACD"))
    if uid in CAMARA_ORIGINAL:
        url = CAMARA_ORIGINAL[uid]
        candidates.append((f"camara_{sha256(url.encode()).hexdigest()[:16]}.html", url, "original", True))
    errors = []
    for filename, url, role, camara in candidates:
        for source in sources:
            path = source / filename
            if path.is_file():
                try:
                    result["versions"].append(version(path.read_bytes(), url, role, row, camara))
                except ValueError as exc:
                    errors.append({"url": url, "reason": str(exc)})
                break
    if errors:
        result.update(errors=errors, bucket="failed", reason="publication_verification_failed")
    if result["versions"]:
        result.update(bucket="full_text", reason=None)
    return result


def replay(output, caches, generation=None):
    from zipfile import Path as ZipPath

    rows = {}
    for row in inventory(generation):
        uid = row["senate_id"]
        if uid in rows:
            raise ValueError(f"duplicate inventory ID {uid}")
        rows[uid] = row
    details = {}
    counts = {}
    with ZipFile(DATA / "acquisition-captures.zip") as archive:
        sources = [ZipPath(archive), *caches]
        for source in sources:
            for path in sorted(source.iterdir(), key=lambda p: p.name):
                if not re.fullmatch(r"senado_urn_[a-f0-9]{16}\.xml", path.name):
                    continue
                raw = path.read_bytes()
                if ET.fromstring(raw).find("documentos/documento") is None:
                    continue  # Empty URN lookup has no inventory identity.
                docs = f1.documents(raw, "DetalheDocumento")
                if len(docs) != 1 or (uid := docs[0].get("id")) not in rows or uid in details:
                    continue
                urn = (docs[0].findtext("identificacao/urlDocumento") or "").partition("?urn=")[2]
                if sha256(urn.encode()).hexdigest()[:16] != path.name[11:-4]:
                    raise ValueError(f"URN cache key mismatch for {uid}")
                details[uid] = f1.detail(raw, rows[uid])
                details[uid]["detail_capture"] = {"url": f"{f1.BASE}/urn?urn={urn}",
                                                   "sha256": sha256(raw).hexdigest()}
        output.mkdir(parents=True, exist_ok=True)
        digest = sha256()
        with NamedTemporaryFile(dir=output, delete=False) as ledger:
            try:
                for uid, row in sorted(rows.items()):
                    evidence = row if "publications" in row else details.get(uid)
                    record = acquire(row, evidence, sources)
                    line = f1.encoded(record)
                    ledger.write(line)
                    digest.update(line)
                    year = counts.setdefault(row["date"][:4], {})
                    year.setdefault(row["tier"], Counter())[record["bucket"]] += 1
            except BaseException:
                Path(ledger.name).unlink()
                raise
    report = {"coverage": "f1_generation" if generation else "nine_frozen_annual_lists",
              "acts": len(rows), "ledger_sha256": digest.hexdigest(),
              "years": counts, "tiers": {
                  tier: {bucket: sum(year.get(tier, {}).get(bucket, 0) for year in counts.values())
                         for bucket in BUCKETS} for tier in "ABC"}}
    Path(ledger.name).replace(output / "acts.jsonl")
    f1.atomic(output / "summary.json", f1.encoded(report))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", action="append", default=[], type=Path)
    parser.add_argument("--generation", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.output, args.cache, args.generation)["tiers"], indent=2))
