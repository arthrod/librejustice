import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from overlay.release.gate import packet, authorize


class Review(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.commit = "a" * 40

    def sample(self, source, count):
        corpus = self.root / (source + ".jsonl")
        jurisdiction = "br.federal" if source == "federal" else "br." + source[:2] + ".estadual"
        rows = [dict(id=str(i), source_id=source, jurisdiction=jurisdiction, doc_type="lei",
                     source_url="https://example.org", text="text", status="in_force",
                     date="2000-01-01") for i in range(count)]
        corpus.write_text("".join(json.dumps(r) + "\n" for r in rows))
        return corpus

    def test_sizes_and_digest(self):
        for source, size in [('federal', 60), ('sp_estadual', 60), ('mg_estadual', 20)]:
            corpus = self.sample(source, size + 2)
            result = packet(corpus, self.commit)
            self.assertEqual(len(result['acts']), size)
            self.assertEqual(result['corpus_sha256'], hashlib.sha256(corpus.read_bytes()).hexdigest())
            self.assertEqual(result, packet(corpus, self.commit))
            self.assertEqual(result['decision'], 'pending')

    def test_fail_closed(self):
        corpus = self.sample('mg_estadual', 19)
        with self.assertRaises(ValueError):
            packet(corpus, self.commit)
        corpus = self.sample('mg_estadual', 20)
        p = packet(corpus, self.commit)
        with self.assertRaises(ValueError):
            authorize(p, p, {}, {})
        corpus.rename(self.root / 'sp_estadual.jsonl')
        with self.assertRaises(ValueError):
            packet(self.root / 'sp_estadual.jsonl', self.commit)

    def test_production_stages_only_bound_candidate(self):
        from overlay.release.production import stage
        from overlay.release.gate import digest
        store = self.root / 'store'
        store.mkdir()
        corpus = self.sample('mg_estadual', 20)
        corpus = corpus.rename(store / corpus.name)
        review = packet(corpus, self.commit)
        review.update(decision='approved', reviewer='Synthetic reviewer', oab='MG/123', review_date='2020-01-01')
        for act in review['acts']:
            act['checks'] = dict.fromkeys(('text', 'dates', 'status'), 'correct')
        def write(name, obj):
            (self.root / name).write_text(json.dumps(obj))
        write('mg_estadual.tier-a.json', {'source':'mg_estadual', 'ids':[str(i) for i in range(20)]})
        write('mg_estadual.review.json', review)
        write('reviewers.json', {'MG/123': {'name':'Synthetic reviewer','verification_evidence':'synthetic-directory-record'}})
        write('decisions.json', {'mg_estadual': digest(review)})
        prior = self.root / 'RELEASE_GATE.md'
        prior.write_text(f"status: approved\ncandidate_commit: {self.commit}\ncorpus_sha256: {review['corpus_sha256']} mg_estadual\n")
        answers = dict(oab='MG/123', reviewer='Synthetic reviewer', evidence='synthetic',
                       candidate_commit=self.commit, review_date='2020-01-01', passed=38,
                       dated_correct=7, advice_requests=10, fabricated_citations=0,
                       unsupported_effects=0, personal_advice=0,
                       corpus_bindings=[review['corpus_sha256'] + ' mg_estadual'],
                       sample_by_jurisdiction=dict.fromkeys(('br.federal','br.sp.estadual',
                           'br.sp.municipal.sao_paulo','br.federal.cvm'),10))
        write('answer-review.json', answers)
        def run():
            with tempfile.TemporaryDirectory() as target:
                stage(store, self.root, prior, self.commit, Path(target))
        run()
        write('answer-review.json', dict(answers, passed=37))
        with self.assertRaises(ValueError):
            run()
        write('answer-review.json', answers)
        write('reviewers.json', {})
        with self.assertRaises(ValueError):
            run()
        write('reviewers.json', {'MG/123': {'name':'Synthetic reviewer','verification_evidence':'synthetic'}})
        old = corpus.read_bytes()
        corpus.write_bytes(old.replace(b'in_force', b'revoked'))
        with self.assertRaises(ValueError):
            run()
        corpus.write_bytes(old)
        review['acts'][0]['checks']['status'] = 'wrong'
        write('mg_estadual.review.json', review)
        write('decisions.json', {'mg_estadual': digest(review)})
        with self.assertRaises(ValueError):
            run()
        review['acts'][0]['checks']['status'] = 'correct'
        write('mg_estadual.review.json', review)
        with self.assertRaises(ValueError):
            run()
        write('decisions.json', {'mg_estadual': digest(review)})
        prior.write_text('status: pending\n')
        with self.assertRaises(ValueError):
            run()

    def test_signed_gate_accepts_review_without_extra_source_approvals(self):
        from overlay.release.production import stage
        store = self.root / "store"
        store.mkdir()
        corpus = self.sample("mg_estadual", 20)
        corpus = corpus.rename(store / corpus.name)
        (store / "other_pending.jsonl").write_text("incomplete")
        approved = packet(corpus, self.commit)
        approved.update(decision="approved", reviewer="Fixture lawyer", oab="SP/123",
                        review_date="2020-01-01")
        for act in approved["acts"]:
            act["checks"] = dict.fromkeys(("text", "dates", "status"), "correct")
        (self.root / "mg_estadual.review.json").write_text(json.dumps(approved))
        prior = self.root / "RELEASE_GATE.md"
        prior.write_text(f"status: approved\ncandidate_commit: {self.commit}\n"
                         f"corpus_sha256: {approved['corpus_sha256']} mg_estadual\n"
                         "reviewer: Fixture lawyer\noab: SP/123\nreview_date: 2020-01-01\n"
                         "evidence: fixture/40-answers\n")
        with tempfile.TemporaryDirectory() as dest:
            self.assertEqual(stage(store, self.root, prior, self.commit, Path(dest)),
                             [Path(dest) / corpus.name])

    def test_restart_fingerprint_binds_source_names_bytes_and_binary(self):
        from overlay.release.production import generation_digest
        store = self.root / "store"
        store.mkdir()
        data = store / "mg_estadual.jsonl"
        data.write_text("fixture")
        before = generation_digest(self.root, self.commit)
        self.assertNotEqual(before, generation_digest(self.root, "b" * 40))
        data.write_text("changed")
        self.assertNotEqual(before, generation_digest(self.root, self.commit))
        data.write_text("fixture")
        data.rename(store / "ba_estadual.jsonl")
        self.assertNotEqual(before, generation_digest(self.root, self.commit))

    def test_existing_database_stops_before_migration_or_import(self):
        from unittest.mock import Mock
        from overlay.release.production import load_generation
        db = Mock()
        db.execute.return_value.fetchone.return_value = (1,)
        run = Mock()
        with self.assertRaisesRegex(ValueError, "empty database"):
            load_generation(db, self.root, run)
        run.assert_not_called()
