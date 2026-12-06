from email.message import Message
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import BaseHandler
from urllib.response import addinfourl

from overlay.ingest.parsers.federal import camara_transport as transport

ROBOTS = b"User-agent: *\nDisallow: /legin/fed/private\n"
TERMS = b"Seus direitos 1. Initial clause 42. Last clause YouTube"
ACT = transport.ORIGIN + "/legin/fed/lei/teste.html"
BLOCKED = "https://legis.senado.leg.br/norma/1"


class MemoryHTTPS(BaseHandler):
    """Handle HTTPS before urllib's real network handler, including redirect attempts."""
    handler_order = 100

    def __init__(self, now):
        self.now = now
        self.calls = []
        self.replies = {
            transport.ORIGIN + "/robots.txt": (200, ROBOTS),
            transport.TERMS: (200, TERMS),
            ACT: (200, b"act"),
        }

    def https_open(self, req):
        url = req.full_url
        self.calls.append((url, self.now(), req.get_header("User-agent")))
        status, body = self.replies[url]
        headers = Message()
        headers["Content-Type"] = "text/html"
        if status == 302:
            headers["Location"] = BLOCKED
        response = addinfourl(BytesIO(body), headers, url, status)
        response.msg = str(status)
        return response


class CamaraTransportTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.capture = transport.Capture(self.directory)
        self.now = 100.0
        self.enterContext(patch.object(transport.time, "monotonic", lambda: self.now))
        self.enterContext(patch.object(transport.time, "sleep", self.advance))
        self.server = MemoryHTTPS(lambda: self.now)
        self.capture.open.__self__.add_handler(self.server)
        self.enterContext(patch.object(transport, "REVIEWED_ROBOTS", transport.digest(ROBOTS)))
        self.enterContext(patch.object(transport, "REVIEWED_TERMS", transport.digest(TERMS)))

    def advance(self, seconds):
        self.now += seconds

    def test_identification_spacing_and_cache(self):
        self.capture.preflight()
        self.assertEqual(self.capture.get(ACT), b"act")
        self.assertEqual(self.capture.get(ACT), b"act")
        self.assertEqual([row[0] for row in self.server.calls], [
            transport.ORIGIN + "/robots.txt", transport.TERMS, ACT])
        starts = [row[1] for row in self.server.calls]
        self.assertTrue(all(b - a >= 2 for a, b in zip(starts, starts[1:])))
        self.assertTrue(all(row[2] == transport.AGENT for row in self.server.calls))

    def test_external_paths_robots_and_redirect_never_open_target(self):
        self.capture.preflight()
        for url in [BLOCKED, ACT + "?download", transport.ORIGIN + "/legin/fed/private/1",
                    transport.ORIGIN + "/legin/fed/lei/sendto_form"]:
            with self.subTest(url=url), self.assertRaises(PermissionError):
                self.capture.get(url)
        self.server.replies[ACT] = (302, b"")
        with self.assertRaises(HTTPError) as error:
            self.capture.get(ACT)
        error.exception.close()
        self.assertEqual(error.exception.code, 302)
        self.assertEqual([row[0] for row in self.server.calls[2:]], [ACT])

    def test_denial_stops_all_subsequent_publisher_traffic(self):
        self.capture.preflight()
        self.server.replies[ACT] = (403, b"")
        with self.assertRaises(HTTPError) as error:
            self.capture.get(ACT)
        error.exception.close()
        with self.assertRaises(PermissionError):
            self.capture.get(ACT + "2")
        self.assertEqual(len(self.server.calls), 3)

    def test_changed_terms_invalidate_previous_successful_preflight(self):
        self.capture.preflight()
        self.server.replies[transport.TERMS] = (200, TERMS.replace(b"Last", b"Changed"))
        with self.assertRaises(PermissionError):
            self.capture.preflight()
        with self.assertRaises(PermissionError):
            self.capture.get(ACT)
        self.assertNotIn(ACT, [row[0] for row in self.server.calls])

    def test_short_http_200_is_replayed_as_incomplete(self):
        truncated = addinfourl(BytesIO(b"<article>prefix"), {"Content-Length": "1024"}, ACT, 200)
        with patch.object(self.capture, "open", return_value=truncated), self.assertRaises(transport.TruncatedTransfer):
            self.capture._request(ACT)
        receipt = self.capture.rows[ACT]
        self.assertEqual(receipt["transfer_error"], "content_length_mismatch")
        self.assertEqual(receipt["status"], 200)
        with self.assertRaises(transport.TruncatedTransfer):
            transport.replay_get(self.directory, self.capture.rows, ACT)

    def test_gzip_content_hash_is_over_the_decoded_publication(self):
        import gzip

        body = b"official publication"
        wire = gzip.compress(body)
        response = addinfourl(BytesIO(wire), {"Content-Encoding": "gzip", "Content-Length": str(len(wire))}, ACT, 200)
        with patch.object(self.capture, "open", return_value=response):
            self.assertEqual(self.capture._request(ACT), body)
        self.assertEqual(self.capture.rows[ACT]["sha256"], transport.digest(body))
