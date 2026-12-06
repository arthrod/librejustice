"""Verify the RS discovery captures and replay two bounded official inventories offline."""
import hashlib
import html
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
OVERLAY = HERE.parents[1]
GAZETTE = OVERLAY / "fixtures/raw/rs_estadual/diario_2018_04_17.pdf"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pdf_text(path):
    return subprocess.check_output(
        ["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"],
        encoding="utf-8", timeout=60,
    )


def gazette_inventory():
    """Read complete named sections bounded by the next printed section heading."""
    section = None
    boundaries = []
    acts = []
    for page, text in enumerate(pdf_text(GAZETTE).split("\f"), 1):
        for line in map(str.strip, text.splitlines()):
            if line in {"Leis", "Decretos", "Atos de Delegação de Competência"}:
                boundaries.append((line, page))
                section = {"Leis": "lei", "Decretos": "decreto"}.get(line)
                continue
            if not section or not line.startswith(("LEI ", "DECRETO ")):
                continue
            heading = re.fullmatch(r"(LEI|DECRETO) N[º°] ([0-9.]+), DE (\d+) DE (\w+) DE (\d{4})\.", line)
            if not heading:
                raise ValueError(f"Unexpected act heading on Gazette page {page}: {line}")
            kind, number, day, month, year = heading.groups()
            if (kind.lower(), day, month, year) != (section, "16", "ABRIL", "2018"):
                raise ValueError(f"Unexpected document type or date: {line}")
            number = number.replace(".", "")
            acts.append({"id": f"urn:jl:rs_estadual:{section}:2018-04-16;{number}", "page": page})
    if boundaries != [("Leis", 5), ("Decretos", 8), ("Atos de Delegação de Competência", 21)]:
        raise ValueError(f"Gazette section boundaries changed: {boundaries}")
    if len({act["id"] for act in acts}) != len(acts):
        raise ValueError("Duplicate Gazette identifier")
    return acts


def archive_inventory():
    """The archive's shelf identifiers refer to holdings, not individual statutes."""
    text = pdf_text(HERE / "fundo-legislacao.pdf")
    _, section = text.split("3.1.2. Legislação Estadual\n")
    section, _ = section.split("3.1.3. Legislação Avulsa Rio-Grande do Sul")
    # Shelf 650 is the only year field wrapped onto the next line.
    section, n = re.subn(r"1907;\s+650\n\s+1911/1912", "1907;1911/1912  650", section)
    if n != 1:
        raise ValueError("Missing two-line date for shelf 650")
    rows = re.findall(r"^\S.*?\s{2,}(\d{4}(?:[;/]\d{4})*)[ \t]+(\d+[A-Z]?)\s*$", section, re.M)
    if len({shelf for _, shelf in rows}) != len(rows) or not rows:
        raise ValueError("Missing or duplicate shelf identifiers")
    return {
        "scope": "Arquivo Histórico do RS, Fundo Documental Legislação, section 3.1.2",
        "unique_shelf_ids": len(rows),
        "year_and_shelf_id_sha256": digest("".join(f"{year}\t{shelf}\n" for year, shelf in rows).encode()),
    }


def catalogue_inventory(captures):
    entries = {}
    totals = set()
    for page in range(1, 22):
        body = captures.read(f"dados-rs/catalogue-{page:02d}.html").decode()
        total, = re.findall(r"(\d+) conjuntos de dados encontrados", body)
        totals.add(int(total))
        for slug, title in re.findall(r'<h2 class="dataset-heading">\s*<a href="/dataset/([^"]+)" title="([^"]+)"', body):
            if slug in entries:
                raise ValueError(f"Duplicate catalogue entry: {slug}")
            entries[slug] = html.unescape(title)
    if totals != {len(entries)}:
        raise ValueError(f"Published catalogue totals {totals} differ from unique titles {len(entries)}")
    return {
        "scope": "Dados RS public catalogue dataset listings",
        "unique_datasets": len(entries),
        "sorted_slug_and_title_sha256": digest("".join(f"{k}\t{v}\n" for k, v in sorted(entries.items())).encode()),
    }


def replay():
    sources = json.loads((HERE / "sources.json").read_text())
    with ZipFile(HERE / "discovery.zip") as captures:
        expected_members = {source["member"] for source in sources if "member" in source}
        if set(captures.namelist()) != expected_members or len(captures.namelist()) != len(expected_members):
            raise ValueError("Capture archive member list differs from receipts")
        for source in sources:
            data = captures.read(source["member"]) if "member" in source else (OVERLAY / source["path"]).read_bytes()
            if len(data) != source["bytes"] or digest(data) != source["sha256"]:
                raise ValueError(f"Capture differs from receipt: {source['url']}")
        catalogue = catalogue_inventory(captures)
    return {"statewide_act_count": None, "catalogue": catalogue, "archive": archive_inventory(),
            "gazette": {"edition": "DOE RS 72, 2018-04-17", "scope": "Atos do Governador / Leis and Decretos",
                        "acts": gazette_inventory()}}


if __name__ == "__main__":
    actual = replay()
    expected = json.loads((HERE / "summary.json").read_text())
    if actual != expected:
        raise SystemExit("Offline result differs from the reviewed summary")
    print(json.dumps(actual, indent=2, ensure_ascii=False))
