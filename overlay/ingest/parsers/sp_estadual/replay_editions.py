"""Read-only inventory of preserved ALESP editions, acquisition ledgers and parser cache."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import sqlite3
from collections import defaultdict
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Edition:
    kind: str
    path: Path
    aliases: tuple[Path, ...]
    sha256: str


# Acquisition artifacts (e.g. hundreds of thousands of HTML blobs) are not editions.
_ARTIFACT_STORES = {
    "assets", "attachment-ocr", "blobs", "detail", "gazette", "listing", "reviews",
    "finance", "mismatches", "examples",
}


def _digest(path: Path) -> str:
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def _cache_files(directory: Path) -> Iterator[Path]:
    for bucket in sorted(directory.iterdir()):
        if bucket.is_dir():
            yield from sorted(bucket.glob("*.json.gz"))


def _cache_digest(directory: Path) -> str:
    # The relative path plus the digest of its compressed bytes identifies each entry.
    digest = hashlib.sha256()
    for path in _cache_files(directory):
        digest.update(path.relative_to(directory).as_posix().encode() + b"\0")
        digest.update(bytes.fromhex(_digest(path)))
    return digest.hexdigest()


def _check_wal(path: Path) -> None:
    wal = path.with_name(path.name + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError(f"Nonempty WAL at {wal}. Supply a frozen, checkpointed ledger.")


def _raise_walk_error(exc: OSError) -> None:
    raise exc


def discover_editions(state: Path, unified: Path) -> list[Edition]:
    """Hash all files; group exact replicas, preserving their complete list of locations."""
    files = defaultdict(list)
    caches = []
    for root in (state, unified):
        if not root.is_dir():
            raise FileNotFoundError(root)
        for name, children, names in os.walk(root, onerror=_raise_walk_error):
            directory = Path(name)
            if "normalized-cache" in children:
                cache = directory / "normalized-cache"
                caches.append(Edition("cache", cache, (cache,), _cache_digest(cache)))
            children[:] = sorted(c for c in children if c not in _ARTIFACT_STORES
                                 and c != "normalized-cache")
            for filename in ("sp_estadual.jsonl", "acquisition.sqlite"):
                if filename in names:
                    path = directory / filename
                    if filename == "acquisition.sqlite":
                        _check_wal(path)
                    stat = path.stat()
                    files[filename, stat.st_dev, stat.st_ino].append(path)
    grouped = defaultdict(list)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for paths, digest in zip(files.values(), pool.map(_digest, (p[0] for p in files.values()))):
            kind = "jsonl" if paths[0].suffix == ".jsonl" else "acquisition"
            grouped[kind, digest].extend(paths)
    editions = [Edition(kind, min(paths), tuple(sorted(paths)), digest)
                for (kind, digest), paths in grouped.items()]
    return sorted(editions + caches, key=lambda e: (e.kind, e.path))


def _records(edition: Edition) -> Iterator[dict]:
    if edition.kind == "jsonl":
        digest = hashlib.sha256()
        with edition.path.open("rb") as source:
            for line in source:
                digest.update(line)
                yield json.loads(line)
        if digest.hexdigest() != edition.sha256:
            raise ValueError(f"Edition changed during replay: {edition.path}")
    elif edition.kind == "cache":
        digest = hashlib.sha256()
        for path in _cache_files(edition.path):
            compressed = path.read_bytes()
            digest.update(path.relative_to(edition.path).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(compressed).digest())
            document, _status = json.loads(gzip.decompress(compressed))
            yield document
        if digest.hexdigest() != edition.sha256:
            raise ValueError(f"Parser cache changed during replay: {edition.path}")
    elif edition.kind == "acquisition":
        _check_wal(edition.path)
        uri = edition.path.resolve().as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            for row in db.execute("SELECT * FROM acts ORDER BY id"):
                yield dict(row)
        _check_wal(edition.path)
        if _digest(edition.path) != edition.sha256:
            raise ValueError(f"Ledger changed during replay: {edition.path}")
    else:
        raise ValueError(f"Unknown edition kind {edition.kind}")


def stream_rows(edition: Edition, wanted: set[str] | None = None) -> Iterator[tuple[str, dict]]:
    """Yield publisher IDs and original rows. Raw ledgers expose acts.id/url/sha/fetched."""
    key = "id" if edition.kind == "acquisition" else "id_norma"
    for index, row in enumerate(_records(edition), 1):
        value = row.get(key) if isinstance(row, dict) else None
        if not isinstance(value, (str, int)) or not str(value).isascii() or not str(value).isdecimal():
            raise ValueError(f"{edition.path} row {index} has invalid {key}: {value!r}")
        identifier = str(value)
        if wanted is None or identifier in wanted:
            yield identifier, row
