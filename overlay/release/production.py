"""Bootstrap a disposable production generation from reviewed bytes only."""
from datetime import date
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


def load_generation(db, state, run):
    # Serialize against packaged cron while reserving this database for immutable publication.
    db.execute("SELECT pg_advisory_lock(hashtextextended('overlay.native.sync',0))")
    # Reject reused databases, including partially imported generations.
    if db.execute("SELECT count(*) FROM pg_class WHERE relnamespace IN "
                  "(SELECT oid FROM pg_namespace WHERE nspname !~ '^pg_' "
                  "AND nspname <> 'information_schema') AND relkind IN ('r','p','v','m','f')").fetchone()[0]:
        raise ValueError("production requires an empty database")
    db.execute("CREATE TABLE jl_reviewed_generation(singleton boolean PRIMARY KEY CHECK(singleton))")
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


def main():
    import psycopg
    from overlay.native.export import export
    from overlay.loader.corpus import VALIDATOR
    from overlay.loader.snapshot import snapshot

    commit = Path("/etc/jl-candidate").read_text().strip()
    if commit != os.environ["LIBREJUSTICE_API_VERSION"]:
        raise ValueError("packaged binary and requested deployment commit differ")
    evidence = Path("/review")
    with tempfile.TemporaryDirectory() as directory:
        state = Path(directory)
        store = state / "store"
        store.mkdir()
        paths = stage(Path("/candidate"), evidence, evidence / "RELEASE_GATE.md", commit, store)
        snapshot(store, state, VALIDATOR.validate)
        export(paths, state)
        os.environ.update(JL_OVERLAY_STORE_DIR=str(store), LIBREJUSTICE_STATE_DIR=directory)
        with psycopg.connect(os.environ["LIBREJUSTICE_DB_URL"], autocommit=True) as db:
            load_generation(db, state, subprocess.run)
        os.execvp("lj-server", ["lj-server"])


if __name__ == "__main__":
    main()
