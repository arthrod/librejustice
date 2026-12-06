import gzip
import hashlib
import json
from datetime import date
from urllib.error import HTTPError

from overlay.native import inventory_refresh as refresh


def test_failed_day_and_next_day_recovery(tmp_path, capsys):
    def blocked(url):
        raise HTTPError(url, 403, "Forbidden", {}, None)

    day = date(2026, 12, 4)
    assert refresh.run(tmp_path, "federal", day, lambda: blocked) == 1
    assert "403" in capsys.readouterr().err
    xml = b'<ListaDocumento><documentos><documento id="42"><tipo>LEI</tipo><dataassinatura>04/12/2026</dataassinatura></documento></documentos></ListaDocumento>'
    urls = []
    def fetch(url):
        urls.append(url)
        return xml
    tomorrow = date(2026, 12, 5)
    for _ in range(2):
        assert refresh.run(tmp_path, "federal", tomorrow, lambda: fetch) == 0
    assert urls == [refresh.BASE + "/lista?ano=2026"]
    root = tmp_path / "federal"
    assert (root / str(day) / "attempts.jsonl").read_text().count("403") == 1
    rows = (root / str(tomorrow) / "2026.jsonl").read_text().splitlines()
    assert [json.loads(row)["senate_id"] for row in rows] == ["42"]


def test_state_snapshot_matches_captured_bytes(tmp_path):
    xml = b'<normas><norma><idNorma>99</idNorma><idTipo>1</idTipo></norma></normas>'
    day = date(2026, 12, 5)
    assert refresh.run(tmp_path, "sp_estadual", day, lambda: lambda url: xml) == 0
    out = tmp_path / "sp_estadual" / str(day)
    assert gzip.decompress((out / "normas.xml.gz").read_bytes()) == xml
    receipt = json.loads((out / "inventory.json").read_bytes())
    assert receipt["sha256"] == hashlib.sha256(xml).hexdigest()
    assert receipt["inventory_count"] == 1


def test_malformed_retry_after_still_journals_failure(tmp_path):
    def busy(url):
        raise HTTPError(url, 429, "Too many requests", {"Retry-After": "unknown"}, None)
    day = date(2026, 12, 5)
    assert refresh.run(tmp_path, "sp_estadual", day, lambda: busy) == 1
    assert "429" in (tmp_path / "sp_estadual" / str(day) / "attempts.jsonl").read_text()


def test_rate_limit_survives_next_invocation(tmp_path):
    calls = []
    def busy(url):
        calls.append(url)
        raise HTTPError(url, 429, "Too many requests", {"Retry-After": "172800"}, None)
    for d in (4, 5):
        assert refresh.run(tmp_path, "sp_estadual", date(2026, 12, d), lambda: busy) == 1
    assert calls == [refresh.ALESP]


def test_resume_new_year_after_second_list_fails(tmp_path):
    calls = []
    def fetch(url):
        calls.append(url)
        if len(calls) == 2:
            raise ConnectionError("interrupted")
        return b"<ListaDocumento><documentos/></ListaDocumento>"
    day = date(2026, 1, 1)
    assert refresh.run(tmp_path, "federal", day, lambda: fetch) == 1
    assert refresh.run(tmp_path, "federal", day, lambda: fetch) == 0
    assert [url[-4:] for url in calls] == ["2025", "2026", "2026"]


def test_state_checks_own_robots_and_honors_publisher_delay():
    client = refresh.AlespClient("fixture@example.org")
    calls = []
    def read(url):
        calls.append(url)
        return b"User-agent: *\nCrawl-delay: 9\nDisallow: /repositorio/"
    client.read = read
    import pytest
    with pytest.raises(PermissionError):
        client(refresh.ALESP)
    assert calls == ["https://www3.al.sp.gov.br/robots.txt"]
    assert client.interval == 9
