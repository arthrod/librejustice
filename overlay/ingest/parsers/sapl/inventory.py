"""Freeze and compare official state SAPL inventory responses offline."""

import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata
import zlib
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlsplit



SUPPORTED_UFS = ("ac", "al", "am", "ro")


def origin(uf):
    if uf not in SUPPORTED_UFS:
        raise ValueError("unsupported SAPL legislature")
    return f"https://sapl.al.{uf}.leg.br"


def page_url(uf, page):
    return f"{origin(uf)}/api/norma/normajuridica/?page_size=500&page={page}&ordering=id"


def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(content)
    Path(tmp.name).replace(path)


def save(path, value):
    atomic(path, (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode())


def integer(value):
    if type(value) is not int or value < 1:
        raise ValueError("expected positive integer")
    return value


def validate_links(links, uf, page, pages):
    for key, expected in (("previous", page - 1 if page > 1 else None),
                          ("next", page + 1 if page < pages else None)):
        link = links[key]
        if link is None and expected is None:
            continue
        if not isinstance(link, str) or expected is None:
            raise ValueError("unexpected pagination link")
        url = urlsplit(link)
        target = urlsplit(page_url(uf, expected))
        query = parse_qs(url.query, keep_blank_values=True)
        query.setdefault("page", ["1"])  # SAPL omits page=1 on the previous link.
        if (url.scheme not in ("http", "https") or url.netloc != target.netloc
                or url.path != target.path or query != parse_qs(target.query) or url.fragment):
            raise ValueError("unexpected pagination link")


def parse_page(raw, number, *, uf=None, require_origin=False):
    document = json.loads(raw)
    pg = document["pagination"]
    page, total, pages, start, end = (integer(pg[k]) for k in
                                      ("page", "total_entries", "total_pages", "start_index", "end_index"))
    rows = document["results"]
    if (page != number or page > pages or pages > total or end > total or start > end
            or not isinstance(rows, list) or len(rows) != end - start + 1
            or (page == 1 and start != 1) or (page == pages and end != total)):
        raise ValueError("invalid page boundaries")
    for key, expected in (("next_page", page + 1 if page < pages else None),
                          ("previous_page", page - 1 if page > 1 else None)):
        if key in pg and pg[key] != expected:
            raise ValueError(f"inconsistent {key}")
    if require_origin and (pages == 1 or not pg.get("links")):
        raise ValueError("partial page lacks evidence of publisher origin")
    if uf is not None and "links" in pg:
        validate_links(pg["links"], uf, page, pages)
    identities = set()
    for row in rows:
        key = integer(row["id"])
        integer(row["ano"])
        integer(row["tipo"])
        if key in identities:
            raise ValueError(f"duplicate id {key}")
        identities.add(key)
    return total, pages, start, end, rows


def state_tier(row):
    # SAPL's tipo IDs belong to each legislature. Its display title starts
    # with the publisher's type name followed by the official number.
    title = row.get("__str__")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("missing SAPL type label")
    kind = re.split(r"\s+n[º°]\s*|,\s+de\b", title.casefold(), maxsplit=1)[0]
    kind = "".join(ch for ch in unicodedata.normalize("NFD", kind) if not unicodedata.combining(ch))
    kind = " ".join(kind.split())
    if kind in {
        "constituicao", "constituicao estadual", "constituicao do estado",
        "constituicao do estado do amazonas", "constituicao do estado de alagoas",
        "emenda constitucional", "emenda a constituicao", "emenda a constituicao estadual",
        "lei", "lei ordinaria", "lei complementar", "lei complementar consolidada",
    }:
        return "A"
    number = str(row.get("numero") or "").strip().replace(".", "")
    if kind in {"decreto-lei", "decreto lei"} or (
        kind == "decreto" and re.fullmatch(r"[1-9][0-9]*", number)
    ):
        return "B"
    return "C"


def inspect(uf, root, *, freeze=None, on_page=None, verify_origin=False):
    errors, receipts, records = [], {}, {}
    tiers = Counter(A=0, B=0, C=0) if uf in ("ac", "am", "al") else None
    total = pages = None
    last_page = last_end = 0
    files = sorted((int(m[1]), p) for p in root.glob("*.json*")
                   if (m := re.fullmatch(r"([1-9][0-9]*)\.json(?:\.gz)?", p.name)))
    manifest_path = root / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_bytes())
        if manifest["uf"] != uf or manifest["first_url"] != page_url(uf, 1):
            raise ValueError("wrong inventory origin")
        total, pages = integer(manifest["count"]), integer(manifest["pages"])
    except (OSError, ValueError, TypeError, KeyError) as exc:
        errors.append(f"manifest: {exc}" if manifest_path.exists() else "final manifest missing")
        manifest = {}
        total = pages = None

    if manifest and (root / "acquisition-report.json").exists():
        errors.append("acquisition has not completed revalidation")
    stored_hashes = manifest.get("sha256")
    if manifest and uf in ("am", "al") and stored_hashes is None:
        errors.append("final manifest missing page hashes")
    report_path = root / "report.json"
    if stored_hashes is None and report_path.exists():
        try:
            stored_hashes = json.loads(report_path.read_bytes())["sha256"]
        except (ValueError, OSError, TypeError, KeyError):
            errors.append("invalid stored page hashes")
    if stored_hashes is not None and not isinstance(stored_hashes, dict):
        errors.append("invalid hash manifest")
        stored_hashes = {}
    for n, path in files:
        try:
            raw = path.read_bytes()
            if path.suffix == ".gz":
                raw = gzip.decompress(raw)
            digest = sha256(raw).hexdigest()
            if (stored_hashes is not None or path.suffix == ".gz") and (stored_hashes or {}).get(str(n)) != digest:
                raise ValueError("capture hash mismatch")
            t, p, start, end, rows = parse_page(
                raw, n, uf=uf if verify_origin else None, require_origin=verify_origin and not manifest
            )
            if total is None:
                total, pages = t, p
            if (t, p) != (total, pages):
                raise ValueError("publisher totals changed")
            if n <= last_page or start < last_end + (n - last_page) or (n == last_page + 1 and start != last_end + 1):
                raise ValueError("conflicting page positions")
            if any(row["id"] in records for row in rows):
                raise ValueError("duplicate id across pages")
            if tiers is not None:
                # Validate the whole page before adding any of its counts.
                tiers.update([state_tier(row) for row in rows])
            for row in rows:
                records[row["id"]] = row
            if on_page is not None:
                on_page(n, digest, rows)
            receipts[str(n)] = digest
            last_page, last_end = n, end
            if freeze:
                target = freeze / f"{n}.json.gz"
                if not target.exists() or gzip.decompress(target.read_bytes()) != raw:
                    atomic(target, gzip.compress(raw, mtime=0))
        except (ValueError, OSError, EOFError, zlib.error, TypeError, KeyError) as exc:
            errors.append(f"page {n}: {exc}")

    if stored_hashes is not None and set(stored_hashes) != set(receipts):
        errors.append("captured pages differ from stored hashes")
    missing = [n for n in range(1, (pages or 0) + 1) if str(n) not in receipts]
    if missing or len(records) != total:
        errors.append("incomplete coverage")
    years, types = Counter(), Counter()
    cross = defaultdict(Counter)
    for row in records.values():
        year, tipo = str(row["ano"]), str(row["tipo"])
        years[year] += 1
        types[tipo] += 1
        cross[year][tipo] += 1
    report = dict(uf=uf, status="partial" if errors else "complete", publication="pending",
                  total_entries=total, total_pages=pages, unique_ids=len(records),
                  missing_pages=missing, errors=errors, by_year=years, by_tipo=types,
                  by_year_tipo=dict(cross), sha256=receipts)
    if tiers is not None:
        report["by_tier"] = tiers
    if freeze:
        conflicts = [error for error in errors if error not in ("incomplete coverage", "final manifest missing")]
        if conflicts:
            raise ValueError("capture conflicts prevent freeze: " + ", ".join(conflicts))
        if manifest:
            save(freeze / "manifest.json", dict(manifest, sha256=receipts))
        save(freeze / "report.json", report)
    return report, records


def diff(before, after):
    return dict(added=sorted(after.keys() - before.keys()), removed=sorted(before.keys() - after.keys()),
                changed=sorted(k for k in before.keys() & after.keys() if before[k] != after[k]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("acquire", "replay", "freeze", "diff"))
    parser.add_argument("uf", choices=SUPPORTED_UFS)
    parser.add_argument("root", type=Path)
    parser.add_argument("other", nargs="?", type=Path)
    args = parser.parse_args()
    if (args.other is not None) != (args.action in ("freeze", "diff")):
        parser.error("freeze and diff require a second directory")
    if args.action == "acquire":
        from .transport import acquire
        acquire(args.uf, args.root)
    report, records = inspect(args.uf, args.root)
    if args.action == "freeze":
        if args.other.exists() and any(args.other.iterdir()):
            parser.error("freeze destination must be empty")
        if any(error not in ("incomplete coverage", "final manifest missing") for error in report["errors"]):
            print(json.dumps(report, sort_keys=True))
            return 1
        inspect(args.uf, args.root, freeze=args.other)
    if args.action == "diff":
        second, after = inspect(args.uf, args.other)
        print(json.dumps(dict(before=report, after=second, diff=diff(records, after)), sort_keys=True))
        return int("partial" in (report["status"], second["status"]))
    print(json.dumps(report, sort_keys=True))
    return int(report["status"] == "partial")


if __name__ == "__main__":
    raise SystemExit(main())
