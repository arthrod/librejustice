"""Report tier counts and the digest of an official ALESP normas.xml capture."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from .alesp import DEFAULT_ID_TIPO_MAP, _parse_normas_root


def classify_tier(type_id, raw_number):
    kind = DEFAULT_ID_TIPO_MAP.get(type_id)
    number = (raw_number or "").replace(".", "").strip()
    if kind in {"lei", "lei.complementar", "emenda.constitucional", "constituicao"}:
        return "A"
    elif kind in {"decreto.lei", "decreto.lei.complementar"} or (
        kind == "decreto" and re.fullmatch(r"[1-9][0-9]*", number)
    ):
        return "B"
    else:
        return "C"


def summarize(capture: bytes) -> dict:
    root = _parse_normas_root(capture)
    if root.tag != "normas" or root.find("norma") is None:
        raise ValueError("Expected a nonempty normas.xml inventory")
    tiers = Counter(A=0, B=0, C=0)
    types = Counter()
    ids = set()
    for row in root.findall("norma"):
        identifier = (row.findtext("idNorma") or "").strip()
        if not identifier or identifier in ids:
            raise ValueError(f"Missing or repeated ALESP idNorma: {identifier!r}")
        ids.add(identifier)
        type_id = (row.findtext("idTipo") or "").strip()
        tier = classify_tier(type_id, row.findtext("numero"))
        tiers[tier] += 1
        types[type_id] += 1
    return {"source_url": "https://www3.al.sp.gov.br/repositorio/dados-abertos/output/xml/normas.xml",
            "sha256": hashlib.sha256(capture).hexdigest(), "inventory_count": len(ids),
            "tiers": tiers, "by_id_tipo": types}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    print(json.dumps(summarize(parser.parse_args().capture.read_bytes()), indent=2, sort_keys=True))
