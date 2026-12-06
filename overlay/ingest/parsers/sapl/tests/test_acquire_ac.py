"""Offline only. A stub records each attempted publisher request."""
from email.message import Message
from io import BytesIO
from urllib.error import HTTPError

import pytest

from overlay.ingest.parsers.sapl import acquire_ac as ac


class Response(BytesIO):
    status = 200
    headers = Message()


def test_serial_restart_denial(tmp_path, monkeypatch):
    now = [10.0]
    monkeypatch.setattr(ac.time, "time", lambda: now[0])
    monkeypatch.setattr(ac.time, "sleep", lambda n: now.__setitem__(0, now[0] + n))
    calls = []

    def fetch(req, timeout):
        calls.append(now[0])
        if len(calls) == 2:
            raise HTTPError(req.full_url, 403, "denied", Message(), None)
        return Response(b"policy")

    client = ac.Host(tmp_path, fetch)
    client.request(ac.ORIGIN + "/robots.txt")
    restart = ac.Host(tmp_path, fetch)
    with pytest.raises(PermissionError):
        restart.request(ac.ORIGIN + "/")
    with pytest.raises(PermissionError):
        ac.Host(tmp_path, fetch).request(ac.ORIGIN + "/")
    assert calls == [70, 130]


def test_source_url_bound_to_frozen_identity():
    assert ac.source_url({"id": 1671, "ano": 2000, "texto_integral":
        "http://sapl.al.ac.leg.br/media/sapl/public/normajuridica/2000/1671/file.doc"}) == (
        ac.ORIGIN + "/media/sapl/public/normajuridica/2000/1671/file.doc")
    for value in ("https://evil.test/file", ac.ORIGIN + "/admin/login", ac.ORIGIN +
                  "/media/sapl/public/normajuridica/2000/55/file.doc"):
        assert ac.source_url({"id": 1671, "ano": 2000, "texto_integral": value}) is None
