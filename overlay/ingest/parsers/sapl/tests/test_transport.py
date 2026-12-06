from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from overlay.ingest.parsers.sapl.inventory import inspect, page_url
from overlay.ingest.parsers.sapl.transport import acquire, Client, STATE_USER_AGENT


def response(body):
    result = BytesIO(body)
    result.status = 200
    return result


class TransportTests(unittest.TestCase):
    @patch("overlay.ingest.parsers.sapl.transport.time.sleep")
    def test_policy_identity_retry(self, sleep):
        client = Client("ac")
        url = page_url("ac", 1)
        client.open = Mock(side_effect=[
            response(b"User-agent: *\nDisallow: /private\nCrawl-delay: 60"),
            HTTPError(url, 503, "busy", {"Retry-After": "75"}, None), response(b"page")])
        self.assertEqual(client.read(url), b"page")
        self.assertEqual(client.interval, 60)
        sleep.assert_any_call(75)
        self.assertEqual(client.open.call_args.args[0].get_header("User-agent"), STATE_USER_AGENT)
        with self.assertRaises(PermissionError):
            client.read(client.origin + "/private")
        for target in (url.replace("https:", "http:"), url.replace(".br/", ".br.evil/")):
            with self.assertRaises(ValueError):
                client.read(target)
        self.assertEqual(client.open.call_count, 3)

    @patch("overlay.ingest.parsers.sapl.transport.time.sleep")
    def test_identified_robots_delay_and_explicit_denials(self, sleep):
        url = page_url("ac", 1)
        for code in (401, 403, 429, 451):
            with self.subTest(code=code):
                client = Client("ac")
                client.open = Mock(side_effect=[
                    response(b"User-agent: *\nCrawl-delay: 2.5"),
                    HTTPError(url, code, "denied", {}, None),
                ])
                with self.assertRaises(HTTPError):
                    client.read(url)
                self.assertEqual(client.open.call_count, 2)
                self.assertGreaterEqual(client.interval, 2.5)
                for call in client.open.call_args_list:
                    self.assertIn("https://librejustice.org", call.args[0].get_header("User-agent"))

    @patch("overlay.ingest.parsers.sapl.transport.time.sleep")
    def test_group_wildcard_query_and_end_anchor(self, sleep):
        client = Client("ac")
        policy = b"""User-agent: *
Disallow: /

User-agent: JusticaLivre
Crawl-delay: 4
Disallow: /api/*?page=2$
Allow: /api/public/?page=2$

User-agent: Other
Disallow: /

User-agent: JusticaLivre
Disallow: /files/*.pdf$
"""
        client.open = Mock(side_effect=[response(policy)] + [response(b"ok") for _ in range(2)])
        for path in ("/api/private/?page=2", "/files/nested/doc.pdf"):
            with self.assertRaises(PermissionError):
                client.read(client.origin + path)
        for path in ("/api/private/?page=20", "/api/public/?page=2"):
            self.assertEqual(client.read(client.origin + path), b"ok")
        self.assertEqual(client.interval, 4)
        self.assertEqual(client.open.call_count, 3)

    @patch("overlay.ingest.parsers.sapl.transport.time.sleep")
    def test_resume_waits_before_robots_after_denied_page(self, sleep):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            client = Client("ac", root)
            url = page_url("ac", 1)
            client.open = Mock(side_effect=[
                response(b"User-agent: *\nCrawl-delay: 60"),
                HTTPError(url, 403, "denied", {}, BytesIO()),
            ])
            with self.assertRaises(HTTPError):
                client.read(url)
            sleep.reset_mock()
            resumed = Client("ac", root)
            resumed.open = Mock(side_effect=HTTPError(url, 403, "denied", {}, BytesIO()))
            with self.assertRaises(HTTPError):
                resumed.read(url)
            self.assertGreater(sleep.call_args.args[0], 59)
            self.assertEqual(resumed.open.call_args.args[0].full_url, client.origin + "/robots.txt")
            with self.assertRaisesRegex(ValueError, "origin"):
                Client("ro", root)

    def test_plain_text_denial_is_not_an_empty_robots_policy(self):
        client = Client("ac")
        client.open = Mock(side_effect=[response(b"Access denied")])
        with self.assertRaisesRegex(ValueError, "robots"):
            client.read(page_url("ac", 1))
        self.assertEqual(client.open.call_count, 1)

    @patch("overlay.ingest.parsers.sapl.transport.Client.read")
    def test_resume_and_verify_receipts(self, read):
        def data(n):
            return json.dumps(dict(pagination=dict(page=n, total_entries=2, total_pages=2,
                                                   start_index=n, end_index=n),
                                   results=[dict(id=n, ano=2020, tipo=1, __str__=f"Lei ordinária nº {n}, de 2020")])).encode()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            read.side_effect = [data(1), TimeoutError("timeout")]
            with self.assertRaises(TimeoutError):
                acquire("ro", root)
            partial = json.loads((root / "acquisition-report.json").read_bytes())
            self.assertEqual(partial["missing_pages"], [2])
            read.side_effect = [data(2)]
            acquire("ro", root)
            self.assertEqual(inspect("ro", root)[0]["status"], "complete")
            self.assertEqual(read.call_count, 3)
            (root / "1.json").write_bytes(data(2))
            with self.assertRaisesRegex(ValueError, "invalid receipt"):
                acquire("ro", root)
