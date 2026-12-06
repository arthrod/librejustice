"""Bind an independently captured law file to its original SAPL inventory row."""

from hashlib import sha256
import json
from urllib.parse import urlsplit

from .inventory import atomic, origin


def trace_sample(uf, captures, records, destination):
    receipt = json.loads((captures / "sample-record.json").read_bytes())
    row = records[receipt["id"]]
    original = row["texto_integral"]
    parts = urlsplit(original)
    if parts.scheme not in {"http", "https"} or parts.netloc != urlsplit(origin(uf)).netloc:
        raise ValueError("sample does not identify an official same-host text")
    url = parts._replace(scheme="https").geturl()
    if receipt["url"] != url:
        raise ValueError("sample URL differs from original record")
    source, = captures.glob("sample.*")
    content = source.read_bytes()
    digest = sha256(content).hexdigest()
    if not content or digest != receipt["sha256"]:
        raise ValueError("law sample capture hash mismatch")
    path = destination / source.name
    atomic(path, content)
    return dict(id=row["id"], title=row["__str__"].strip(), record_url=origin(uf) + row["link_detail_backend"],
                original_text_url=original, url=url, sha256=digest, path=str(path))
