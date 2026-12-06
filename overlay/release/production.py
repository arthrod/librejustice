"""Bootstrap a disposable production generation from reviewed bytes only."""
from contextlib import contextmanager
from datetime import date
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .gate import authorize, packet


def stage(store, evidence, prior, commit, target):
    gate = prior.read_text()
    if re.findall(r"^status: (.*)$", gate, re.M) != ["approved"]:
        raise ValueError("prior lawyer release gate has not passed")
    if re.findall(r"^candidate_commit: (.*)$", gate, re.M) != [commit]:
        raise ValueError("prior release gate is for another candidate")

    def read(name):
        return json.loads((evidence / name).read_bytes())

    def optional(name):
        return read(name) if (evidence / name).exists() else None

    reviewers = optional("reviewers.json")
    # Preserve the answer-level review independently of the source sample.
    answers = optional("answer-review.json")
    if answers is None:
        fields = {}
        for key in ("reviewer", "oab", "review_date", "evidence"):
            values = re.findall(rf"^{key}: (.+)$", gate, re.M)
            if len(values) != 1 or not values[0].strip():
                raise ValueError(f"prior lawyer release gate requires {key}")
            fields[key] = values[0]
        if date.fromisoformat(fields["review_date"]) > date.today():
            raise ValueError("future review date")
    else:
        lawyer = reviewers.get(answers.get("oab"), {}) if reviewers is not None else None
        if (not answers.get("oab") or not answers.get("reviewer")
                or lawyer is not None and (not lawyer.get("verification_evidence") or lawyer.get("name") != answers.get("reviewer"))
                or not answers.get("evidence") or answers.get("candidate_commit") != commit
                or answers.get("sample_by_jurisdiction") != dict.fromkeys(
                    ("br.federal", "br.sp.estadual", "br.sp.municipal.sao_paulo", "br.federal.cvm"), 10)
                or not 38 <= answers["passed"] <= 40 or answers["dated_correct"] != 7
                or not 10 <= answers["advice_requests"] <= 40
                or any(answers[key] != 0 for key in (
                    "fabricated_citations", "unsupported_effects", "personal_advice"))):
            raise ValueError("prior answer review is incomplete or failed")
        if date.fromisoformat(answers["review_date"]) > date.today():
            raise ValueError("future answer review")
    decisions = optional("decisions.json")
    approved = re.findall(r"^corpus_sha256: (.*)$", gate, re.M)
    sources = {binding.partition(" ")[2] for binding in approved}
    bindings = []
    paths = []
    for path in sorted(store.glob("*.jsonl")):
        if path.stem not in sources:
            continue
        copy = target / path.name
        shutil.copyfile(path, copy)
        source = copy.stem
        inventory = evidence / (source + ".tier-a.json")
        expected = packet(copy, commit, inventory if inventory.exists() else None)
        authorize(expected, read(source + ".review.json"), reviewers, decisions)
        bindings.append(expected["corpus_sha256"] + " " + source)
        paths.append(copy)
    if not paths or sorted(approved) != sorted(bindings):
        raise ValueError("prior release gate corpus mismatch")
    if answers is not None and sorted(answers["corpus_bindings"]) != sorted(bindings):
        raise ValueError("answer review is stale")
    return paths


def generation_digest(state, commit):
    fingerprint = hashlib.sha256(commit.encode())
    for source in sorted((state / "store").glob("*.jsonl")):
        fingerprint.update(source.name.encode() + b"\0")
        with source.open("rb") as data:
            fingerprint.update(hashlib.file_digest(data, "sha256").digest())
    return fingerprint.hexdigest()


def load_generation(db, state, run):
    db.execute("SELECT pg_advisory_lock(hashtextextended('overlay.native.sync',0))")
    fingerprint = generation_digest(state, os.environ.get("LIBREJUSTICE_API_VERSION", ""))
    sealed = db.execute("SELECT to_regclass('public.jl_reviewed_generation')").fetchone()[0]
    if sealed:
        row = db.execute("SELECT digest FROM jl_reviewed_generation WHERE singleton").fetchone()
        if row != (fingerprint,):
            raise ValueError("production requires an empty database or the identical completed generation")
    else:
        # ParadeDB initializes extension-owned tables and views before the first connection.
        if db.execute("""SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                         WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
                           AND c.relkind IN ('r','p','v','m','f') AND NOT EXISTS (
                            SELECT 1 FROM pg_depend d WHERE d.classid='pg_class'::regclass AND d.objid=c.oid
                            AND d.deptype='e' AND d.refclassid='pg_extension'::regclass)""").fetchone()[0]:
            raise ValueError("production requires an empty database")
        db.execute("CREATE TABLE jl_reviewed_generation(singleton boolean PRIMARY KEY CHECK(singleton), digest text NOT NULL)")
        run(["lj-ingest", "migrate"], check=True)
        db.execute("INSERT INTO facet_value(uid,facet,label,sort) VALUES('geo:BR','geo','Brasil',0) "
                   "ON CONFLICT(uid) DO NOTHING")
        for command in ("load-legal-corpus", "precompute"):
            run(["lj-ingest", command], check=True)
    db.execute("CREATE TEMP TABLE reviewed(uid text PRIMARY KEY)")
    with db.cursor().copy("COPY reviewed FROM STDIN") as stream:
        for path in (state / "ingest/corpus").glob("*.json"):
            stream.write_row((json.loads(path.read_bytes())["text_uid"],))
    if db.execute("""WITH missing AS (SELECT uid FROM reviewed EXCEPT SELECT text_uid FROM legal_text),
                         extra AS (SELECT text_uid FROM legal_text EXCEPT SELECT uid FROM reviewed)
                     SELECT * FROM missing UNION ALL SELECT * FROM extra LIMIT 1""").fetchone():
        raise ValueError("native database differs from reviewed corpus")
    from overlay.native.sync import verify_pending
    db.execute("CREATE TEMP TABLE pending AS SELECT uid FROM reviewed")
    verify_pending(db, state / "ingest/corpus")
    if not sealed:
        with db.transaction():
            db.execute((Path(__file__).parents[1] / "native/state_sources.sql").read_text())
            db.execute("INSERT INTO jl_reviewed_generation VALUES(true,%s)", (fingerprint,))


@contextmanager
def staging_directory(parent):
    # The native reader keeps this descriptor through exec and owns the staged
    # store until the process exits. A competing reader cannot remove its files.
    with (parent / ".jl-reviewed.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.set_inheritable(lock.fileno(), True)
        for stale in parent.glob("jl-reviewed-*"):
            if stale.is_dir() and not stale.is_symlink():
                shutil.rmtree(stale)
        with tempfile.TemporaryDirectory(prefix="jl-reviewed-", dir=parent) as directory:
            yield Path(directory)


def main():
    import psycopg
    from overlay.native.export import export
    from overlay.loader.corpus import VALIDATOR
    from overlay.loader.snapshot import snapshot

    commit = Path("/etc/jl-candidate").read_text().strip()
    if commit != os.environ["LIBREJUSTICE_API_VERSION"]:
        raise ValueError("packaged binary and requested deployment commit differ")
    evidence = Path("/review")
    with staging_directory(Path(tempfile.gettempdir())) as state:
        store = state / "store"
        store.mkdir()
        paths = stage(Path("/candidate"), evidence, evidence / "RELEASE_GATE.md", commit, store)
        snapshot(store, state, VALIDATOR.validate)
        export(paths, state)
        os.environ.update(JL_OVERLAY_STORE_DIR=str(store), LIBREJUSTICE_STATE_DIR=str(state))
        with psycopg.connect(os.environ["LIBREJUSTICE_DB_URL"], autocommit=True) as db:
            load_generation(db, state, subprocess.run)
        os.execvp("lj-server", ["lj-server"])


if __name__ == "__main__":
    main()
