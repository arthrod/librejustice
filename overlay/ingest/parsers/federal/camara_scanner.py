"""Join the verified F2 year/type captures, offline, to their publisher detail links."""

from datetime import date
import json
import re
from zipfile import ZipFile

from .legin_crosscheck import DATA, MONTHS, camara_ids, verified
from .senate_inventory import listing


def detail_links(page, year, kind):
    """Read actual result anchors. Require the URL and its own title to identify the same act."""
    expected = camara_ids(page, year, kind)
    directory, slug, title_prefix = {
        "LEI-n": ("lei", "lei", "Lei"),
        "LCP": ("leicom", "leicomplementar", "Lei Complementar"),
    }[kind]
    link_pattern = re.compile(
        rf"https://www2\.camara\.leg\.br/legin/fed/{directory}/[0-9-]+/{slug}-"
        rf"([0-9]+(?:-[a-z]+)?)-([0-9]+)-([a-z]+)-{year}-([0-9]+)-norma-pl\.html"
    )
    links = {}
    publisher_ids = set()
    for url, title in re.findall(
        r'<h3 class="busca-resultados__cabecalho">\s*<a [^>]*href="([^"]+)"[^>]*>([^<]+)</a>',
        page,
    ):
        match = link_pattern.fullmatch(url)
        if not match:
            raise ValueError(f"unexpected Câmara detail URL: {url}")
        number, day, month, publisher_id = match.groups()
        title_parts = re.fullmatch(
            rf"{title_prefix} nº ([\d.]+(?:-[A-Z]+)?), de (\d+)º? de (\w+) de {year}", title, re.I
        )
        if not title_parts:
            raise ValueError(f"unexpected Câmara result title: {title}")
        title_number, title_day, title_month = title_parts.groups()
        if (title_number.replace(".", "").lower(), int(title_day), title_month.lower().replace("ç", "c")) != (
            number, int(day), month
        ):
            raise ValueError(f"Câmara heading and URL disagree: {url}")
        signed = date(year, MONTHS.index(title_month.lower()) + 1, int(day))
        identity = f"{kind}:{signed}:{number.upper()}"
        if identity in links or publisher_id in publisher_ids:
            raise ValueError(f"duplicate Câmara act: {url}")
        links[identity] = {"detail_url": url, "camara_id": publisher_id}
        publisher_ids.add(publisher_id)
    if expected != links.keys():
        raise ValueError(f"unbound Câmara result in {year}")
    return links


def matched_rows(data=DATA):
    """Return one provenance-bound row per matched Senate and Câmara identity."""
    sources = json.loads((data / "camara/sources.json").read_bytes())["years"]
    baseline = json.loads((data / "senate/summary.json").read_bytes())["years"]
    matched = []
    with ZipFile(data / "senate/annual-lists.zip") as senate, ZipFile(data / "camara/yearly-search.zip") as camara:
        for year in sorted(sources.keys() & baseline.keys()):
            source = sources[year]
            kind = source["senate_type"]
            page = verified(camara, year + ".html", source).decode()
            links = detail_links(page, int(year), kind)
            raw = verified(senate, year + ".json", baseline[year])
            rows, _ = listing(raw, int(year))
            identities = {}
            for act in json.loads(raw)["ListaDocumento"]["documentos"]["documento"]:
                row = rows[act["id"]]
                if row["type"] != kind:
                    continue
                number = row["number"]
                if suffix := act.get("complemento"):
                    number += "-" + suffix.upper()
                identity = f"{kind}:{row['date']}:{number}"
                if identity in identities and identities[identity] != act["id"]:
                    raise ValueError(f"ambiguous Senate identity: {identity}")
                identities[identity] = act["id"]
            for identity in links.keys() & identities.keys():
                row = rows[identities[identity]]
                matched.append({
                    **row, **links[identity], "identity": identity, "year": int(year),
                    "number": identity.rsplit(":", 1)[1], "query_url": source["url"],
                    "query_sha256": source["sha256"], "senate_sha256": baseline[year]["sha256"],
                })
    for key in ("senate_id", "camara_id"):
        if len({row[key] for row in matched}) != len(matched):
            raise ValueError(f"duplicate {key} in matched identities")
    return sorted(matched, key=lambda row: row["identity"])


if __name__ == "__main__":
    for match in matched_rows():
        print(json.dumps(match, sort_keys=True, ensure_ascii=False))
