"""Freeze a year's Senate list and detail evidence; replay defaults to offline."""

import argparse
from collections import Counter
from datetime import date, datetime
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from .senate_transport import SenateClient

BASE = "https://legis.senado.leg.br/dadosabertos/legislacao"


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        name = tmp.name
    Path(name).replace(path)


def capture(root, key, url, fetch):
    """A request receipt binds resumable data to its URL and content hash."""
    receipt = root / "captures" / (key + ".json")
    if receipt.exists():
        ref = json.loads(receipt.read_bytes())
        digest = ref.get("sha256", "")
        if ref.get("url") != url or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError(f"invalid receipt for {url}")
        data = (root / "blobs" / digest[:2] / digest).read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"capture hash mismatch for {url}")
        return data, ref
    if fetch is None:
        raise FileNotFoundError(f"missing capture for {url}")
    data = fetch(url)
    digest = sha256(data).hexdigest()
    ref = {"url": url, "sha256": digest}
    return data, ref


def preserve(root, key, data, ref):
    receipt = root / "captures" / (key + ".json")
    if not receipt.exists():
        digest = ref["sha256"]
        atomic(root / "blobs" / digest[:2] / digest, data)
        atomic(receipt, encoded(ref))


def documents(data, kind):
    root = ET.fromstring(data)
    docs = root.find("documentos")
    if root.tag != kind or len(root.findall("documentos")) != 1 or any(child.tag != "documento" for child in docs):
        raise ValueError(f"invalid {kind} response")
    return list(docs)


def tier(kind):
    kind = kind.strip()
    family = kind.partition("-")[0]
    if family in {"CON", "CONST", "EMC", "LCT", "ECR", "LCP", "LEI", "DEL", "MPV"}:
        return "A"
    return "B" if kind == "DEC-n" else "C"


def listing(data, year):
    if data.lstrip().startswith(b"{"):
        envelope = json.loads(data).get("ListaDocumento", {})
        container = envelope.get("documentos")
        if not isinstance(container, dict) or not isinstance(container.get("documento"), list):
            raise ValueError("invalid Senate JSON annual list")
        acts = container["documento"]
    else:
        acts = [
            {"id": act.get("id"), **{node.tag: node.text for node in act}}
            for act in documents(data, "ListaDocumento")
        ]
    rows = {}
    originals = {}
    duplicates = Counter()
    for act in acts:
        uid = act.get("id", "")
        kind = (act.get("tipo") or "").strip()
        signed = datetime.strptime(act.get("dataassinatura") or "", "%d/%m/%Y").date()
        if not isinstance(uid, str) or not re.fullmatch(r"[0-9]+", uid) or signed.year != year or not kind:
            raise ValueError(f"invalid act {uid} in {year}")
        if uid in originals:
            if originals[uid] != act:
                raise ValueError(f"conflicting Senate rows for {uid} in {year}")
            duplicates[uid] += 1
            continue
        originals[uid] = act
        rows[uid] = {
            "senate_id": uid, "type": kind, "tier": tier(kind), "date": signed.isoformat(),
            "number": act.get("numero"), "ementa": act.get("ementa"),
        }
    return rows, duplicates


def elements(node):
    """Preserve repeated nested publisher elements, including the items of a vide."""
    if not len(node):
        return node.text or ""
    result = {}
    for child in node:
        result.setdefault(child.tag, []).append(elements(child))
    return {tag: values[0] if len(values) == 1 else values for tag, values in result.items()}


def detail(data, row):
    docs = documents(data, "DetalheDocumento")
    if len(docs) != 1 or docs[0].get("id") != row["senate_id"]:
        raise ValueError(f"unexpected Senate detail for {row['senate_id']}")
    doc = docs[0]
    identity = doc.find("identificacao")
    if identity is None or (
        (identity.findtext("tipo") or "").strip() != row["type"]
        or identity.findtext("numero") != row["number"]
        or datetime.strptime(identity.findtext("dataassinatura") or "", "%d/%m/%Y").date().isoformat() != row["date"]
    ):
        raise ValueError(f"Senate list/detail identity differs for {row['senate_id']}")
    for name, tag in [("publicacoes", "publicacao"), ("vides", "vide")]:
        block = doc.find(name)
        if len(doc.findall(name)) != 1 or any(node.tag != tag for node in block):
            raise ValueError(f"invalid Senate detail {name} for {row['senate_id']}")
    return {
        "publications": [elements(node) for node in doc.findall("./publicacoes/publicacao")],
        "vides": [elements(node) for node in doc.findall("./vides/vide")],
    }


def resolve_status(history, observed):
    """Resolve publisher declarations in publication order, without assigning effect dates."""
    labels = {
        "Declaração de Revogação Permanente da Norma no Todo": "revoked",
        "Declaração de Revigoração Permanente da Norma no Todo": "in_force",
    }
    decisions = []
    for index, link in enumerate(history):
        label = link.get("comentario", "")
        if "norma no todo" not in label.casefold():
            continue
        status = labels.get(label, "unknown")
        if (not str(link.get("codnormaposterior", "")).isdecimal()
                or not str(link.get("edicao", "")).isdecimal() or link.get("itens")):
            status = "unknown"
        try:
            published = datetime.strptime(link.get("datapub", ""), "%d/%m/%Y").date().isoformat()
        except ValueError:
            published = None
            if link.get("datapub"):
                status = "unknown"
        if published and published > observed:
            status = "unknown"
        decisions.append((published, index, status))
    if not decisions:
        return "unknown", []
    if len(decisions) > 1:
        if any(day is None for day, _, _ in decisions):
            return "unknown", [i for _, i, _ in decisions]
        latest = max(day for day, _, _ in decisions)
        decisions = [entry for entry in decisions if entry[0] == latest]
    statuses = {status for _, _, status in decisions}
    return statuses.pop() if len(statuses) == 1 else "unknown", [i for _, i, _ in decisions]


def tier_a_status(directory):
    """Replay completed annual inventories and yield F5 decisions with their receipts."""
    directory = Path(directory)
    manifest = (directory / "inventory.json").read_bytes()
    if (directory / "inventory.sha256").read_text().strip() != sha256(manifest).hexdigest() + "  inventory.json":
        raise ValueError("inventory manifest hash mismatch")
    for year, info in json.loads(manifest)["years"].items():
        rows = previous_rows(directory, info)
        raw_list, receipt = capture(directory, f"year/{year}", f"{BASE}/lista?ano={year}", None)
        listed, _ = listing(raw_list, int(year))
        if receipt != info["list_capture"] or rows.keys() != listed.keys():
            raise ValueError(f"incomplete annual inventory for {year}")
        for uid, act in listed.items():
            if act["tier"] != "A":
                continue
            raw, receipt = capture(directory, f"act/{uid}", f"{BASE}/{uid}", None)
            if receipt != rows[uid]["detail_capture"]:
                raise ValueError(f"detail receipt mismatch for {uid}")
            record = detail(raw, act)
            updated = documents(raw, "DetalheDocumento")[0].findtext("dataAtualizacao", "")
            status, indexes = resolve_status(record["vides"], updated[:10])
            yield {**act, "status": "not_verified" if status == "unknown" else status,
                   "act_history": record["vides"], "status_evidence": {
                       "source_url": receipt["url"], "sha256": receipt["sha256"],
                       "vide_indexes": indexes, "publications": record["publications"]}}


def previous_rows(root, info):
    raw = (root / info["file"]).read_bytes()
    if sha256(raw).hexdigest() != info["sha256"]:
        raise ValueError(f"previous inventory hash mismatch for {info['file']}")
    return {row["senate_id"]: row for line in raw.splitlines() if (row := json.loads(line))}


def differences(year, rows, old):
    for uid in sorted(rows.keys() | old.keys()):
        record = {"year": year, "senate_id": uid}
        if uid not in old:
            yield dict(record, change="added")
        elif uid not in rows:
            yield dict(record, change="removed")
        else:
            fields = sorted(k for k in rows[uid] if k != "detail_capture" and rows[uid][k] != old[uid].get(k))
            if fields:
                yield dict(record, change="modified", fields=fields)
            elif rows[uid]["detail_capture"] != old[uid]["detail_capture"]:
                yield dict(record, change="capture_only", fields=["detail_capture"])


def freeze(directory, start, end, *, fetch=None, previous=None):
    """Freeze an inclusive range in its own generation. An interrupted run is resumable."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _freeze(directory, start, end, fetch, previous)


def _freeze(directory, start, end, fetch, previous):
    completed = (directory / "inventory.json").exists()
    if completed:
        fetch = None

    def output(path, data):
        if completed:
            if path.read_bytes() != data:
                raise ValueError(f"frozen inventory replay differs at {path}")
        else:
            atomic(path, data)

    if not 1889 <= start <= end <= date.today().year:
        raise ValueError("invalid Senate inventory year range")
    directory = Path(directory)
    years = range(start, end + 1)
    prior = None
    if previous:
        previous = Path(previous)
        prior = json.loads((previous / "inventory.json").read_bytes())
        if list(map(int, sorted(prior["years"]))) != list(years) or previous.resolve() == directory.resolve():
            raise ValueError("comparison requires a different generation with the same years")
    configuration = {"start": start, "end": end, "previous": str(previous.resolve()) if previous else None}
    settings = directory / "generation.json"
    if settings.exists() and json.loads(settings.read_bytes()) != configuration:
        raise ValueError("use a separate directory for a different generation")
    output(settings, encoded(configuration))
    manifest = {"source": "Senado Federal", "schema_version": 1, "years": {}}
    seen = set()
    changes = []
    for year in years:
        key = f"year/{year}"
        raw, ref = capture(directory, key, f"{BASE}/lista?ano={year}", fetch)
        rows, duplicates = listing(raw, year)
        if seen.intersection(rows):
            raise ValueError(f"Senate ID listed in multiple years including {year}")
        seen.update(rows)
        preserve(directory, key, raw, ref)
        totals = Counter()
        tiers = {"A": 0, "B": 0, "C": 0}
        for uid, row in rows.items():
            key = f"act/{uid}"
            raw, evidence = capture(directory, key, f"{BASE}/{uid}", fetch)
            row.update(detail(raw, row))
            preserve(directory, key, raw, evidence)
            row["detail_capture"] = evidence
            totals[row["type"]] += 1
            tiers[row["tier"]] += 1
        data = b"".join(encoded(rows[uid]) for uid in sorted(rows))
        filename = f"years/{year}.jsonl"
        output(directory / filename, data)
        manifest["years"][str(year)] = {
            "file": filename, "sha256": sha256(data).hexdigest(), "list_capture": ref,
            "count": len(rows), "raw_rows": len(rows) + sum(duplicates.values()),
            "duplicate_rows_by_id": dict(duplicates), "by_type": dict(totals), "by_tier": tiers,
        }
        if prior is not None:
            changes.extend(differences(year, rows, previous_rows(previous, prior["years"][str(year)])))
    if prior is not None:
        output(directory / "changes.jsonl", b"".join(map(encoded, changes)))
    result = encoded(manifest)
    output(directory / "inventory.sha256", (sha256(result).hexdigest() + "  inventory.json\n").encode())
    output(directory / "inventory.json", result)
    return manifest


def with_annual_sample(fetch):
    """Reuse the nine published annual list captures during historical replay."""
    sample = Path(__file__).resolve().parents[3] / "inventories/federal/senate"
    report = json.loads((sample / "summary.json").read_bytes())
    urls = {info["url"]: (year, info["sha256"]) for year, info in report["years"].items()}

    def read(url):
        if url in urls:
            year, digest = urls[url]
            with ZipFile(sample / "annual-lists.zip") as archive:
                raw = archive.read(f"{year}.json")
            if sha256(raw).hexdigest() != digest:
                raise ValueError(f"annual sample hash mismatch for {year}")
            return raw
        if fetch is None:
            raise FileNotFoundError(f"missing capture for {url}")
        return fetch(url)

    return read


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--start", type=int, default=1889)
    parser.add_argument("--end", type=int, default=date.today().year)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--contact", help="contact email for identified online collection; omit for offline replay")
    parser.add_argument("--annual-sample", action="store_true",
                        help="reuse the December 2026 sample lists for historical replay")
    parser.add_argument("--tier-a-status", action="store_true",
                        help="emit status and evidence as JSONL from a frozen generation, offline")
    args = parser.parse_args()
    if args.tier_a_status:
        for row in tier_a_status(args.directory):
            print(json.dumps(row, ensure_ascii=False))
        return
    fetch = SenateClient(args.contact) if args.contact else None
    if args.annual_sample:
        fetch = with_annual_sample(fetch)
    result = freeze(args.directory, args.start, args.end, fetch=fetch, previous=args.previous)
    for year, info in result["years"].items():
        print(year, info["count"], info["by_tier"])


if __name__ == "__main__":
    main()
