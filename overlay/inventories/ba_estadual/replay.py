"""Replay the frozen Bahia directories locally. Requires Python 3 and pdftotext."""

import gzip
import hashlib
import html
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parent
NUMBER = re.compile(r"\bN[º°O]\s*([\d.]+)(?:/|,? DE \d+ DE \w+ DE )(\d{4})\b")
TYPE = re.compile(r"(RESOLUÇÃO(?: DA MESA DIRETORA)?|ATO DA (?:PRESIDÊNCIA|MESA DIRETORA))")
SUPPORT = re.compile(r"RIPD|LGPD - ANEXO|TERMO DE COMPROMISSO|REGIMENTO INTERNO|TABELA DOS VALORES")


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def replay():
    bodies = {}
    receipts = {r["id"]: r for r in json.loads((ROOT / "captures.json").read_text())}
    for receipt in receipts.values():
        if "file" not in receipt:
            continue
        path = ROOT / receipt["file"]
        body = path.read_bytes()
        if path.suffix == ".gz":
            body = gzip.decompress(body)
        require(len(body) == receipt["bytes"], f"Length mismatch for {path}")
        require(hashlib.sha256(body).hexdigest() == receipt["sha256"], f"Hash mismatch for {path}")
        bodies[receipt["id"]] = body

    packages = json.loads(bodies["packages"])
    require(packages["success"] and len(set(packages["result"])) == len(packages["result"]) == 22,
            "Incomplete CKAN package list")
    published = {}
    for number in (153, 110):
        pdf = ROOT / receipts[f"resolution-{number}"]["file"]
        text = subprocess.check_output(["pdftotext", "-layout", str(pdf), "-"]).decode()
        match = re.search(rf"RESOLUÇÃO DA MESA DIRETORA Nº\s*{number}/(\d{{4}})", text.upper())
        require(match, f"Missing resolution heading in {pdf}")
        published[number] = int(match[1])

    items = []
    seen = set()
    for page, expected in [(1, 20), (2, 19)]:
        content = html.unescape(bodies[f"internal-page-{page}"].decode())
        if page == 1:
            require('href="?&page=1&size=20" title="Última Página"' in content, "Last page changed")
        else:
            require('class="paginate-button-next disabled fe-mobile-hide">Último' in content,
                    "Last page incomplete")
        rows = re.split(r'<tr class="table-itens cinza">', content)[1:]
        require(len(rows) == expected, f"Missing rows on page {page}")
        for row in rows:
            row = row.split("</tr>", 1)[0]
            title = re.match(r'\s*<td><strong>([^<]+)</strong></td>', row)[1]
            label = title.upper()
            year = int(re.search(r'\b(?:19|20)\d{2}\b', label)[0])
            item = {"page": page, "title": title, "year": year}
            if SUPPORT.search(label):
                item["identity"] = None
            else:
                kind, number = TYPE.search(label), NUMBER.search(label)
                require(kind and number, f"Unrecognized identity in {title}")
                serial = int(number[1].replace(".", ""))
                cited_year = int(number[2])
                if kind[1] == "RESOLUÇÃO DA MESA DIRETORA" and serial in published:
                    page_url = receipts[f"internal-page-{page}"]["url"]
                    targets = {urljoin(page_url, link) for link in re.findall(r'href="([^"]+)"', row)}
                    require(receipts[f"resolution-{serial}"]["url"] in targets,
                            f"Resolution PDF is missing from the directory row: {title}")
                    cited_year = published[serial]
                require(cited_year == year and serial > 0, f"Ambiguous citation in {title}")
                identity = (kind[1], serial, cited_year)
                require(identity not in seen, f"Duplicate citation {identity}")
                seen.add(identity)
                item["identity"] = dict(zip(("type", "number", "year"), identity))
            items.append(item)

    require(len({i["title"] for i in items}) == len(items), "Duplicate directory row")
    require(len(seen) == 32, "Expected 32 numbered entries")
    return {"catalogue_packages": len(packages["result"]), "directory_entries": len(items),
            "numbered_entries": len(seen), "statewide_denominator": None, "items": items}


if __name__ == "__main__":
    result = replay()
    if "--rows" not in sys.argv:
        del result["items"]
    print(json.dumps(result, ensure_ascii=False, indent=2))
