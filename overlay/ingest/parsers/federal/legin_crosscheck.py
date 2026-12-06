"""Replay F2 from archived yearly publisher responses without network access."""

from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile

from .senate_inventory import listing

DATA = Path(__file__).resolve().parents[3] / "inventories/federal"
MONTHS = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()


def camara_ids(page, year, kind):
    """Accept a complete single results page in the frozen federal search format."""
    totals = re.findall(r"Exibindo resultados de 1 a (\d+) de (\d+)", page)
    if len(totals) != 1 or totals[0][0] != totals[0][1]:
        raise ValueError(f"incomplete Câmara enumeration for {year}")
    entries = re.findall(
        r'<h3 class="busca-resultados__cabecalho">\s*<a [^>]*href="'
        r'https://www2\.camara\.leg\.br/legin/fed/[^"]+"[^>]*>([^<]+)</a>', page,
    )
    if len(entries) != int(totals[0][1]):
        raise ValueError(f"missing Câmara entries for {year}")
    title = {"LEI-n": "Lei", "LCP": "Lei Complementar"}[kind]
    ids = set()
    for entry in entries:
        match = re.fullmatch(rf"{title} nº ([\d.]+(?:-[A-Z]+)?), de (\d+)º? de (\w+) de {year}", entry, re.I)
        if not match:
            raise ValueError(f"unexpected Câmara act: {entry}")
        number, day, month = match.groups()
        signed = date(year, MONTHS.index(month.lower()) + 1, int(day))
        ids.add(f"{kind}:{signed}:{number.replace('.', '').upper()}")
    return ids


def compare(senate, camara):
    denominator = len(senate | camara)
    differences = len(senate ^ camara)
    return dict(denominator=denominator, matched=len(senate & camara),
                senate_only=sorted(senate - camara), camara_only=sorted(camara - senate),
                above_one_percent=100 * differences > denominator if denominator else None)


def verified(archive, name, receipt):
    raw = archive.read(name)
    if sha256(raw).hexdigest() != receipt["sha256"]:
        raise ValueError(f"capture hash mismatch: {name}")
    return raw


def report():
    sources = json.loads((DATA / "camara/sources.json").read_bytes())["years"]
    baseline = json.loads((DATA / "senate/summary.json").read_bytes())["years"]
    result = {}
    with ZipFile(DATA / "senate/annual-lists.zip") as senate, ZipFile(DATA / "camara/yearly-search.zip") as camara:
        for year, source in sources.items():
            page = verified(camara, year + ".html", source).decode()
            kind = source["senate_type"]
            ids = camara_ids(page, int(year), kind)
            comparison = None
            if year in baseline:
                raw = verified(senate, year + ".json", baseline[year])
                rows, _ = listing(raw, int(year))
                selected = set()
                for act in json.loads(raw)["ListaDocumento"]["documentos"]["documento"]:
                    row = rows[act["id"]]
                    if row["type"] != kind:
                        continue
                    # The numeric field drops the suffix of historical Lei 14-A.
                    match = re.search(r" nº ([\d.]+(?:-[A-Z]+)?) de ", act["normaNome"])
                    if not match:
                        raise ValueError(f"unexpected Senate title: {act['normaNome']}")
                    number = match[1].replace(".", "")
                    selected.add(f"{kind}:{row['date']}:{number}")
                comparison = compare(selected, ids)
            result[year] = dict(type=kind, camara_ids=sorted(ids), comparison=comparison)
    return result


if __name__ == "__main__":
    print(json.dumps(report(), ensure_ascii=False, indent=2))
