"""Exercise the generation report against the migrated native article tables."""
import os
from pathlib import Path
import unittest


@unittest.skipUnless(os.getenv("JL_NATIVE_DISPOSABLE_DB") == "1", "requires disposable migrated PostgreSQL")
class StateSourceReport(unittest.TestCase):
    def test_refresh_replaces_the_last_searchable_article(self):
        import psycopg

        sql = Path(__file__).with_name("state_sources.sql").read_text()
        with psycopg.connect(os.environ["LIBREJUSTICE_DB_URL"], autocommit=True) as db, db.transaction(force_rollback=True):
            # Isolate these two sources from other test imports in the same database.
            states = ["rr_estadual", "to_estadual"]
            db.execute("UPDATE legal_article SET source='existing_fixture' WHERE source=ANY(%s)", (states,))

            def refresh():
                db.execute(sql)
                return [source for source, in db.execute(
                    "SELECT source FROM jl_reader_state_sources WHERE source=ANY(%s) ORDER BY source", (states,)
                )]

            def insert(uid, source, slug):
                db.execute("""INSERT INTO legal_text(text_uid,jurisdiction,slug,title,title_key,nature)
                              VALUES (%s,'BR',%s,%s,%s,'lei')""", (uid, slug, uid, uid))
                db.execute("""INSERT INTO legal_article
                              (source,source_uid,text_uid,num,num_key,status,date_debut,content_checksum,texte)
                              VALUES (%s,%s,%s,'1','1','VIGUEUR','2025-01-01',1,'Artigo primeiro.')""",
                           (source, uid, uid))

            insert("roster-hidden", states[1], None)
            self.assertEqual(refresh(), [])
            insert("roster-rr", states[0], "roster-rr")
            self.assertEqual(refresh(), states[:1])
            insert("roster-to", states[1], "roster-to")
            self.assertEqual(refresh(), states)
            db.execute("DELETE FROM legal_article WHERE text_uid='roster-to'")
            self.assertEqual(refresh(), states[:1])
            db.execute("DELETE FROM legal_article WHERE text_uid='roster-rr'")
            self.assertEqual(refresh(), [])
