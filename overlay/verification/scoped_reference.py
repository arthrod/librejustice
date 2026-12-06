"""Check exact law and article lookups against a reader serving federal and SP law."""

import argparse
import json
from urllib.parse import urlencode
from urllib.request import urlopen


def search(base, term, source):
    params = urlencode({"query": term, "source": source, "place": "BR", "limit": 5})
    with urlopen(f"{base.rstrip('/')}/internal/search-textes?{params}", timeout=30) as response:
        return json.load(response)


def verify(base):
    federal_code = "lei-n-8-078-de-11-09-1990"
    for term in ("lei 8078", "CDC art. 49"):
        federal = search(base, term, "federal")
        assert any(row["code"] == federal_code for row in federal["hits"]), (term, federal)
        scoped = search(base, term, "sp_estadual")
        for row in scoped["hits"] + scoped.get("pinned", []):
            assert row["code"] != federal_code, (term, row)
    control = search(base, "imposto", "sp_estadual")
    assert any(row["source"] == "sp_estadual" for row in control["hits"]), control


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    verify(parser.parse_args().base)
