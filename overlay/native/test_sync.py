"""Integration regression for a disposable, migrated native PostgreSQL database.

Run inside the native cron container with JL_NATIVE_DISPOSABLE_DB=1 and the
usual database URL. Uses the packaged lj-ingest binary for load and precompute.
"""

import json
import os
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path


@unittest.skipUnless(
    os.environ.get("JL_NATIVE_DISPOSABLE_DB") == "1",
    "requires disposable migrated PostgreSQL",
)
class IncrementalImport(unittest.TestCase):
    def test_refuse_in_place_changes_to_reviewed_generation(self):
        import psycopg
        from overlay.native.sync import synchronize
        with psycopg.connect(os.environ["LIBREJUSTICE_DB_URL"], autocommit=True) as db:
            db.execute("CREATE TABLE jl_reviewed_generation(singleton boolean PRIMARY KEY)")
            try:
                with self.assertRaisesRegex(ValueError, "reviewed generation"):
                    synchronize(db, Path("/missing"), Path("/missing"),
                                lambda *a, **kw: self.fail("unexpected migration"), setup=True)
            finally:
                db.execute("DROP TABLE jl_reviewed_generation")

    def test_preserve_observations_and_retry_native_precompute(self):
        import psycopg

        from overlay.native.sync import synchronize

        suffix = uuid.uuid4().hex
        original = {
            "id": f"urn:jl:fixture_stub:lei:2024-01-15;{suffix}",
            "source_id": "fixture_stub",
            "jurisdiction": "br.federal",
            "doc_type": "lei",
            "number": suffix,
            "date": "2024-01-15",
            "title": "Teste de importação " + suffix,
            "text": "Primeira redação integral.",
            "articles": [],
            "consolidated": True,
            "status": "in_force",
            "licence": "Test fixture",
            "source_url": "https://example.org/test",
            "fetched_at": "2026-12-02T23:02:25Z",
            "schema_version": "1.0.0",
        }
        newer = {
            **original,
            "fetched_at": "2026-12-03T23:02:25Z",
            "text": "Segunda redação integral.",
            "transcription": {"table_quality": "machine_transcription_unreviewed"},
        }
        url = os.environ["LIBREJUSTICE_DB_URL"]

        def fail_precompute(args, *, check, env):
            if args[-1] == "precompute":
                raise RuntimeError("injected failure after native load")
            return subprocess.run(args, check=check, env=env)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = root / "store"
            store.mkdir()
            handoff = store / "source.jsonl"

            def sync(run=subprocess.run):
                with psycopg.connect(url, autocommit=True) as db:
                    synchronize(db, store, root, run)

            handoff.write_text(json.dumps(original) + "\n")
            sync()
            handoff.write_text(json.dumps(newer) + "\n")
            with self.assertRaisesRegex(RuntimeError, "injected failure"):
                sync(fail_precompute)
            with psycopg.connect(url) as db:
                observed = db.execute(
                    """SELECT o.payload->>'text' FROM jl_native_observation o
                    JOIN jl_native_applied a USING(uid,digest) WHERE o.uid=%s""",
                    (original["id"],),
                ).fetchone()
                self.assertEqual(observed, (original["text"],))
            sync()
            # Simulate upgrading a deployment whose handoff predates table notes.
            with psycopg.connect(url) as db:
                db.execute("UPDATE jl_native_handoff SET render_version=0 WHERE singleton")
                db.execute("UPDATE legal_article SET nota=NULL WHERE text_uid=%s", (original["id"],))
            with self.assertRaisesRegex(RuntimeError, "injected failure"):
                sync(fail_precompute)
            with psycopg.connect(url) as db:
                self.assertEqual(db.execute("SELECT render_version FROM jl_native_handoff").fetchone(), (0,))
            sync()
            with psycopg.connect(url) as db:
                note = db.execute("SELECT nota FROM legal_article WHERE text_uid=%s AND num_key='body'",
                                  (original["id"],)).fetchone()[0]
                self.assertIn("As tabelas foram transcritas por OCR", note)
            with psycopg.connect(url) as db:
                db.execute("UPDATE jl_native_handoff SET render_version=1 WHERE singleton")
                db.execute("UPDATE legal_article SET nota=NULL WHERE text_uid=%s", (original["id"],))
            sync()
            with psycopg.connect(url) as db:
                self.assertIn("OCR", db.execute("SELECT nota FROM legal_article WHERE text_uid=%s",
                                                (original["id"],)).fetchone()[0])
            sync(lambda *args, **kwargs: self.fail("render migration repeated"))
            # An older replay or a metadata downgrade must preserve the observed revision.
            handoff.write_text(
                json.dumps(original)
                + "\n"
                + json.dumps({**newer, "availability": "metadata_only"})
                + "\n"
            )
            sync(lambda *args, **kwargs: self.fail("older handoff triggered reimport"))
            handoff.write_text(
                json.dumps({**newer, "text": "Conflicting simultaneous capture."})
                + "\n"
            )
            with self.assertRaises(psycopg.errors.UniqueViolation):
                sync()
            with psycopg.connect(url) as db:
                uid = (original["id"],)
                self.assertEqual(
                    db.execute(
                        "SELECT count(*) FROM jl_native_observation WHERE uid=%s", uid
                    ).fetchone(),
                    (2,),
                )
                self.assertEqual(
                    db.execute(
                        "SELECT texte FROM legal_article WHERE text_uid=%s AND num_key='body'",
                        uid,
                    ).fetchone(),
                    (newer["text"],),
                )


if __name__ == "__main__":
    unittest.main()
