"""Check canonical first hits in native Brazilian law search against a mixed corpus."""
import json
import sys
from urllib.parse import urlencode
from urllib.request import urlopen

CDC_TITLE = "Lei nº 8.078 de 11/09/1990"


def verify(base):
    for term in ("código de defesa do consumidor", "lei 8078"):
        query = urlencode({"place": "BR", "query": term, "mode": "lexical", "limit": 5})
        with urlopen(f"{base.rstrip('/')}/internal/search-textes?{query}", timeout=90) as response:
            hits = json.load(response)["hits"]
        first = hits[0]["codeTitle"] if hits else None
        print(f"{term}: {first}", flush=True)
        assert first == CDC_TITLE, (term, first)


if __name__ == "__main__":
    verify(sys.argv[1])
