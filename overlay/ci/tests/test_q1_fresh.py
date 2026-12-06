from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from overlay.ci.q1_fresh import Archive, ORIGIN, Publisher


URL = ORIGIN + "/repositorio/legislacao/lei/test.html"


class ArchiveTest(unittest.TestCase):
    def test_damaged_capture_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Archive(Path(tmp))
            ref = archive.save("1", "https://www.al.sp.gov.br/a", 200, {}, b"original")
            (Path(tmp) / "blobs" / ref["sha256"]).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                archive.read("1", ref["url"])

    def test_conflicting_capture_does_not_replace_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Archive(Path(tmp))
            archive.save("1", URL, 200, {}, b"first")
            with self.assertRaises(ValueError):
                archive.save("1", URL, 200, {}, b"later")
            self.assertEqual(archive.read("1", URL)[1], b"first")


def response(status, body=b"", **headers):
    data = BytesIO(body)
    data.status = status
    data.headers = headers
    return data


class PublisherTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.host = self.root / "host-state"

    def publisher(self, name):
        return Publisher(Archive(self.root / name), host_state=self.host)

    def test_denial_survives_archive_change_and_is_archived(self):
        first = self.publisher("first")
        first.open = Mock(side_effect=[
            response(200, b"User-agent: *\nDisallow:\n"),
            response(429, b"rate limited", **{"Retry-After": "3600"}),
        ])
        with patch("overlay.ci.q1_fresh.time.sleep"):
            first.get("1", URL)
        self.assertEqual(first.archive.read("1", URL)[0]["http_status"], 429)
        second = self.publisher("second")
        second.open = Mock(side_effect=AssertionError("unexpected request"))
        self.assertEqual(second.get("2", URL), (None, "publisher_stop"))
        self.assertTrue(second.stop.exists())

    def test_published_spacing_applies_before_next_archive_robots(self):
        first = self.publisher("first")
        first.open = Mock(return_value=response(200, b"User-agent: *\nCrawl-delay: 23\nDisallow: /repositorio"))
        self.assertEqual(first.get("1", URL)[1], "robots_disallow")
        second = self.publisher("second")
        second.open = Mock(return_value=response(403))
        with patch("overlay.ci.q1_fresh.time.sleep") as sleeper:
            second.get("2", URL)
        self.assertGreater(sleeper.call_args.args[0], 22)
        self.assertEqual(second.open.call_count, 1)

    def test_html_at_robots_path_blocks_all_text_requests(self):
        client = self.publisher("archive")
        client.open = Mock(return_value=response(200, b"<html>unavailable</html>"))
        self.assertEqual(client.get("1", URL), (None, "robots_unavailable"))
        self.assertEqual(client.get("2", URL), (None, "publisher_stop"))
        self.assertEqual(client.open.call_count, 1)

    def test_off_origin_never_makes_a_request(self):
        client = self.publisher("archive")
        client.open = Mock(side_effect=AssertionError("unexpected request"))
        self.assertEqual(client.get("1", "https://another.example/a"), (None, "outside_reviewed_origin"))
