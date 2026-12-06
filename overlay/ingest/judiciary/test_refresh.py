from datetime import date
from types import SimpleNamespace

from overlay.ingest.judiciary import refresh as worker


def test_reused_archive_does_not_skip_a_fresh_database(tmp_path, monkeypatch):
    day = date(2021, 1, 4)
    bundle = tmp_path / day.isoformat()
    bundle.mkdir()
    (bundle / ".loaded").touch()
    resources = [
        {"url": "https://example.test/download/" + name}
        for name in ("metadados20210104.json", "textos20210104.zip")
    ]
    monkeypatch.setenv("LIBREJUSTICE_DB_URL", "postgresql://localhost/test")
    monkeypatch.setattr(worker, "catalogue", lambda: resources)
    verified = []
    monkeypatch.setattr(worker, "verify_existing", lambda d, b, r: verified.append(b))
    loaded = set()
    imports = []

    def run(command, **kwargs):
        if command[0] == "lj-ingest":
            imports.append(command[-1])
        elif "-Atc" in command:
            return SimpleNamespace(stdout="\n".join(loaded))
        elif "input" in kwargs:
            assert command[-1] == "day=2021-01-04"
            assert imports == [str(bundle / "stj.jsonl"), "resync-corpus-counts"]
            loaded.add(day.isoformat())

    monkeypatch.setattr(worker.subprocess, "run", run)
    worker.refresh(day, tmp_path, 1)
    worker.refresh(day, tmp_path, 1)
    assert verified == [bundle]
    assert imports == [str(bundle / "stj.jsonl"), "resync-corpus-counts"]


def test_existing_delivery_matches_source_bytes_and_import_rows(tmp_path):
    import hashlib
    import json
    import zipfile

    import pytest

    from overlay.ingest.judiciary import fetch

    day = date(2021, 1, 4)
    metadata, texts = "metadados20210104.json", "textos20210104.zip"
    urls = {name: f"{fetch.SITE}/dataset/{fetch.DATASET}/resource/test/download/{name}"
            for name in (metadata, texts)}
    resources = [{"url": url} for url in urls.values()]
    urls["tribunais.html"] = fetch.CNJ
    (tmp_path / "tribunais.html").write_text(f'<a href="{fetch.CNJ}stj/">STJ</a>')
    (tmp_path / metadata).write_text(json.dumps([{"SeqDocumento": "1", "tipoDocumento": "Decisão",
                                                 "processo": "HC 1", "dataPublicacao": str(day)}]))
    with zipfile.ZipFile(tmp_path / texts, "w") as archive:
        archive.writestr("1.txt", "Decisão de teste.")
    receipts = {name: {"url": url, "sha256": hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()}
                for name, url in urls.items()}
    (tmp_path / "sources.json").write_text(json.dumps(receipts))
    fetch.staged_files(tmp_path, metadata, texts, urls, tmp_path)
    fetch.verify_existing(day, tmp_path, resources)
    (tmp_path / "stj.jsonl").write_text("{}\n")
    with pytest.raises(ValueError, match="stj.jsonl"):
        fetch.verify_existing(day, tmp_path, resources)
    (tmp_path / metadata).write_text("[]")
    with pytest.raises(ValueError, match="Official source receipt mismatch"):
        fetch.verify_existing(day, tmp_path, resources)


def test_conflicting_official_copies_leave_no_delivery(tmp_path, monkeypatch):
    from io import BytesIO
    import pytest
    from overlay.ingest.judiciary import fetch

    prefix = f"{fetch.SITE}/dataset/{fetch.DATASET}/resource"
    first = prefix + "/a/download/metadados20210205.json"
    second = prefix + "/b/download/metadados20210205.json"
    archive = prefix + "/c/download/textos20210205.zip"
    resources = [{"url": value} for value in (second, first, archive)]
    monkeypatch.setattr(fetch, "urlopen", lambda url, timeout: BytesIO(('[{"SeqDocumento":"1","processo":"' + url + '"}]').encode()))
    target = tmp_path / "2021-02-05"
    with pytest.raises(ValueError, match="conflicting official copies"):
        fetch.capture(date.fromisoformat(target.name), target, resources)
    assert not target.exists()
