import os
from pathlib import Path
import subprocess
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[3]


class Refresh(unittest.TestCase):
    def test_interrupted_candidate_leaves_previous_generation_serving(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            active = root / "active"
            active.write_text("previous")
            docker = root / "docker"
            docker.write_text("""#!/bin/sh
case " $* " in
  *" --force-recreate "*) echo offline > "$ACTIVE"; exit 130;;
  *" --wait reader "*) touch "$ACTIVE.interrupted"; exit 130;;
  *" reload "*) echo switched > "$ACTIVE";;
esac
""")
            docker.chmod(0o755)
            commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, cwd=REPO).strip()
            result = subprocess.run(["overlay/release/deploy", "refresh"], cwd=REPO, env=dict(
                os.environ, PATH=directory + ":" + os.environ["PATH"], ACTIVE=str(active),
                JL_BUILD_COMMIT=commit, JL_CANDIDATE_STORE=directory, JL_REVIEW_DIR=directory,
                JL_QUERY_EMBED_URL="http://synthetic-fixture:8080/v1/embeddings"))
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(active.read_text(), "previous")
            self.assertTrue((root / "active.interrupted").exists())

    def test_candidate_search_probe_rejects_bad_responses(self):
        import json
        from overlay.release.search_ready import wait_for_search
        responses = iter([RuntimeError("HTTP 500"), {}, {"hits": []}])
        def fetch():
            response = next(responses)
            if isinstance(response, Exception):
                raise response
            return json.dumps(response)
        wait_for_search(fetch, attempts=3, sleep=lambda _: None)
        with self.assertRaises(RuntimeError):
            wait_for_search(lambda: '{"error":"offline"}', attempts=2, sleep=lambda _: None)
