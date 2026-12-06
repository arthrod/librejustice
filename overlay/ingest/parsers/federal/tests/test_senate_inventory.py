import hashlib
import json
from pathlib import Path

import pytest

from overlay.ingest.parsers.federal.senate_inventory import freeze

BASE = "https://legis.senado.leg.br/dadosabertos/legislacao"
CDC = json.loads((Path(__file__).parents[4] / "fixtures/raw/federal/sample.json").read_text())["senado_xml"].encode()
ACT = b'<documento id="549954"><tipo>LEI-n</tipo><numero>8078</numero><dataassinatura>11/09/1990</dataassinatura><ementa>Consumidor</ementa></documento>'


def captures(acts=ACT):
    return {
        f"{BASE}/lista?ano=1990": b"<ListaDocumento><documentos>" + acts + b"</documentos></ListaDocumento>",
        f"{BASE}/549954": CDC,
    }


def test_freeze_replay_and_publisher_changes(tmp_path):
    first = tmp_path / "first"
    manifest = freeze(first, 1990, 1990, fetch=captures().__getitem__)
    year = manifest["years"]["1990"]
    assert year["by_type"] == {"LEI-n": 1}
    assert year["by_tier"] == {"A": 1, "B": 0, "C": 0}
    data = (first / year["file"]).read_bytes()
    assert year["sha256"] == hashlib.sha256(data).hexdigest()
    row = json.loads(data)
    assert (row["senate_id"], row["date"], row["number"]) == ("549954", "1990-09-11", "8078")
    assert any(p["siglaFonte"] == "DOUS-1990-09-12" for p in row["publications"])
    assert any(v["codnormaposterior"] == "387481" for v in row["vides"])
    assert freeze(first, 1990, 1990, fetch=None) == manifest
    second = tmp_path / "second"
    freeze(second, 1990, 1990, fetch=captures(ACT.replace(b"Consumidor", b"CDC")).__getitem__, previous=first)
    diff = json.loads((second / "changes.jsonl").read_text())
    assert (diff["senate_id"], diff["change"], diff["fields"]) == ("549954", "modified", ["ementa"])


def test_resume_after_unavailable_detail(tmp_path):
    urls = captures()
    with pytest.raises(KeyError):
        freeze(tmp_path, 1990, 1990, fetch={next(iter(urls)): next(iter(urls.values()))}.__getitem__)
    assert not (tmp_path / "inventory.json").exists()
    calls = []
    def resumed(url):
        calls.append(url)
        return urls[url]
    freeze(tmp_path, 1990, 1990, fetch=resumed)
    assert calls == [f"{BASE}/549954"]


@pytest.mark.parametrize("bad", [ACT + ACT.replace(b"Consumidor", b"CDC"), ACT.replace(b"1990", b"1980"), b"<surprise/>"])
def test_invalid_publisher_list_never_publishes(tmp_path, bad):
    with pytest.raises(ValueError):
        freeze(tmp_path, 1990, 1990, fetch=captures(bad).__getitem__)
    assert not (tmp_path / "inventory.json").exists()


def test_identical_publisher_rows_count_as_one_act(tmp_path):
    year = freeze(tmp_path, 1990, 1990, fetch=captures(ACT + ACT).__getitem__)["years"]["1990"]
    assert (year["count"], year["raw_rows"], year["duplicate_rows_by_id"]) == (1, 2, {"549954": 1})


@pytest.mark.parametrize("bad", [
    CDC.replace(b'<documento id="549954">', b'<documento id="549953">'),
    CDC.replace(b"<numero>8078</numero>", b"<numero>8079</numero>"),
    CDC.replace(b"<vides>", b"<extra>").replace(b"</vides>", b"</extra>"),
])
def test_detail_must_identify_listed_act_and_report_links(tmp_path, bad):
    urls = captures()
    urls[f"{BASE}/549954"] = bad
    with pytest.raises(ValueError):
        freeze(tmp_path, 1990, 1990, fetch=urls.__getitem__)
    assert not (tmp_path / "inventory.json").exists()


def test_tampered_raw_evidence_fails_offline_replay(tmp_path):
    year = freeze(tmp_path, 1990, 1990, fetch=captures().__getitem__)["years"]["1990"]
    digest = year["list_capture"]["sha256"]
    (tmp_path / "blobs" / digest[:2] / digest).write_bytes(b"<ListaDocumento/>")
    with pytest.raises(ValueError, match="hash mismatch"):
        freeze(tmp_path, 1990, 1990)


def test_completed_generations_cannot_refetch_missing_receipts(tmp_path):
    urls = captures()
    freeze(tmp_path, 1990, 1990, fetch=urls.__getitem__)
    before = (tmp_path / "years/1990.jsonl").read_bytes()
    (tmp_path / "captures/act/549954.json").unlink()
    with pytest.raises(FileNotFoundError, match="missing capture"):
        freeze(tmp_path, 1990, 1990, fetch=lambda u: pytest.fail("frozen generation made a request"))
    assert (tmp_path / "years/1990.jsonl").read_bytes() == before


def test_duplicate_list_container_cannot_hide_acts(tmp_path):
    urls = captures()
    key = f"{BASE}/lista?ano=1990"
    urls[key] = urls[key].replace(b"<documentos>", b"<documentos/><documentos>")
    with pytest.raises(ValueError):
        freeze(tmp_path, 1990, 1990, fetch=urls.__getitem__)


def test_publisher_denial_stops_before_inventory_request():
    from urllib.error import HTTPError
    from overlay.ingest.parsers.federal.senate_transport import SenateClient

    client = SenateClient("supply@example.org")
    calls = []
    def denied(url):
        calls.append(url)
        raise HTTPError(url, 403, "forbidden", {}, None)
    client.read = denied
    with pytest.raises(HTTPError):
        client(f"{BASE}/lista?ano=1990")
    assert calls == ["https://legis.senado.leg.br/robots.txt"]


def test_frozen_tier_a_status_replays_official_detail(tmp_path):
    from overlay.ingest.parsers.federal import senate_inventory

    freeze(tmp_path, 1990, 1990, fetch=captures().__getitem__)
    row, = senate_inventory.tier_a_status(tmp_path)
    assert row["senate_id"] == "549954" and row["status"] == "not_verified"
    assert row["status_evidence"]["sha256"] == hashlib.sha256(CDC).hexdigest()
    assert len(row["act_history"]) == 117
    capture = tmp_path / "blobs" / row["status_evidence"]["sha256"][:2] / row["status_evidence"]["sha256"]
    capture.write_bytes(CDC + b" ")
    with pytest.raises(ValueError, match="hash mismatch"):
        list(senate_inventory.tier_a_status(tmp_path))
