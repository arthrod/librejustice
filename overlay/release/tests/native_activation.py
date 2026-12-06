"""Exercise real PostgreSQL imports and Caddy cutover using private disposable fixtures.

Run with python -m overlay.release.tests.native_activation PACKAGED_IMAGE POSTGRES_IMAGE.
The first image must contain the production Python dependencies and /etc/jl-candidate.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.parse import urlencode
from uuid import uuid4

from overlay.release.gate import packet

ROOT = Path(__file__).resolve().parents[3]


def cli(*args, **kwargs):
    result = subprocess.run(args, text=True, capture_output=True, **kwargs)
    if result.returncode:
        raise RuntimeError(f"{args} failed ({result.returncode}): {result.stderr}")
    return result.stdout.strip()


def seed(directory, commit, versions, approved):
    store = directory / "candidate"
    review = directory / "review"
    store.mkdir(parents=True)
    review.mkdir()
    bindings = []
    for source, word in versions.items():
        path = store / (source + ".jsonl")
        uf = source[:2]
        with path.open("w") as rows:
            for number in range(1, 21):
                record = dict(id=f"urn:jl:{source}:lei:2000-01-01;{number}", jurisdiction=f"br.{uf}.estadual",
                              source_id=source, doc_type="lei", number=str(number), date="2000-01-01",
                              title=f"Fixture {uf} {number}", text=f"Art. 1º {word} da geração de teste.",
                              articles=[], consolidated=False, status="unknown", licence="Synthetic test",
                              source_url="https://example.org/fixture", fetched_at="2020-01-01T00:00:00Z",
                              schema_version="1.0.0")
                rows.write(json.dumps(record) + "\n")
        result = packet(path, commit)
        bindings.append(f"corpus_sha256: {result['corpus_sha256']} {source}")
        if source in approved:
            result.update(decision="approved", reviewer="Disposable fixture", oab="SP/123", review_date="2020-01-01")
            for act in result["acts"]:
                act["checks"] = dict.fromkeys(("text", "dates", "status"), "correct")
        (review / (source + ".review.json")).write_text(json.dumps(result))
    (review / "RELEASE_GATE.md").write_text("\n".join([
        "status: approved", f"candidate_commit: {commit}", "reviewer: Disposable fixture", "oab: SP/123",
        "review_date: 2020-01-01", "evidence: private synthetic fixture", *bindings, ""]))
    return store, review


def contains_fixture_article(hits, source, term):
    phrase = f"{term} da geração de teste"
    return any(hit["source"] == source and phrase in hit["snippet"].replace("<mark>", "").replace("</mark>", "")
               for hit in hits)


def exercise(image, pg_image, root, *, repository=ROOT):
    commit = cli("docker", "run", "--rm", "--entrypoint", "cat", image, "/etc/jl-candidate")
    prefix = "jl-test-" + uuid4().hex[:10]
    edge = prefix + "-edge"
    cli("docker", "network", "create", "--internal", edge)
    edge_override = root / "edge.json"
    edge_override.write_text(json.dumps({"networks": {"default": {"external": True, "name": edge}}}))
    model = ["docker", "compose", "--profile", "embed", "-p", prefix + "-model", "-f", str(repository / "overlay/release/proxy.yml"),
             "-f", str(edge_override)]
    generations = []
    try:
        cli(*model, "up", "-d", "--wait", "embed-query")
        cli("docker", "run", "-d", "--name", edge, "--network", edge,
            "caddy:2.11.4-alpine", "caddy", "run", "--resume", "--config", "/etc/caddy/Caddyfile")
        address = "http://127.0.0.1:8300"
        def search(source, term):
            url = address + "/internal/search-textes?" + urlencode({"query": term, "source": source})
            hits = json.loads(cli("docker", "exec", edge, "wget", "-SO-", url))["hits"]
            return contains_fixture_article(hits, source, term)

        def start(label, terms, approvals, *, wait=True):
            name = prefix + "-" + label
            folder = root / label
            store, review = seed(folder, commit, terms, approvals)
            override = folder / "override.json"
            override.write_text(json.dumps({
                "services": {"reader": {"image": image},
                             "database": {"image": pg_image}},
                "networks": {"routing": {"external": True, "name": edge}}}))
            env = dict(os.environ, JL_REVIEW_DIR=str(review), JL_CANDIDATE_STORE=str(store),
                       JL_GENERATION=name, JL_BUILD_COMMIT=commit)
            compose = ["docker", "compose", "-p", name, "-f", str(repository/"overlay/release/compose.yml"),
                       "-f", str(override), "--profile", "production"]
            generations.append((compose, env))
            if not wait:
                cli(*compose, "up", "-d", "--no-build", "--wait", "database", env=env)
                # A database-local test trigger pauses the second native law import. The
                # first is already committed and the candidate can be killed deterministically.
                cli(*compose, "exec", "-T", "database", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", env=env,
                    input="""CREATE FUNCTION fixture_pause() RETURNS trigger LANGUAGE plpgsql AS $$
                      BEGIN IF EXISTS (SELECT 1 FROM legal_text) THEN PERFORM pg_sleep(180); END IF;
                      RETURN NEW; END $$;
                      CREATE FUNCTION fixture_attach() RETURNS event_trigger LANGUAGE plpgsql AS $$
                      BEGIN IF to_regclass('public.legal_text') IS NOT NULL AND NOT EXISTS
                      (SELECT 1 FROM pg_trigger WHERE tgname='fixture_pause') THEN
                      CREATE TRIGGER fixture_pause BEFORE INSERT ON legal_text
                      FOR EACH ROW EXECUTE FUNCTION fixture_pause(); END IF; END $$;
                      CREATE EVENT TRIGGER fixture_attach ON ddl_command_end
                      WHEN TAG IN ('CREATE TABLE') EXECUTE FUNCTION fixture_attach();""")
            result = subprocess.run([*compose, "up", "-d", "--no-build", *(["--wait"] if wait else []), "reader"],
                                    env=env, text=True, capture_output=True, timeout=240)
            return name, result, compose, env

        def activate(name):
            health = json.loads(cli("docker", "exec", edge, "wget", "-qO-", f"http://{name}:8300/internal/health"))
            assert health["status"] == "ok" and health["version"] == commit
            from overlay.release.search_ready import probe
            probe(["docker", "exec", edge], name)
            cli("docker", "exec", "-i", edge, "caddy", "reload", "--config", "-", "--adapter", "caddyfile",
                input=f":8300 {{\n reverse_proxy {name}:8300\n}}\n")

        old = {"mg_estadual": "girassol", "ba_estadual": "madressilva"}
        name, result, compose, env = start("first", old, old)
        if result.returncode:
            raise RuntimeError(result.stderr + cli(*compose, "logs", "reader", env=env))
        activate(name)
        assert search("mg_estadual", "girassol") and search("ba_estadual", "madressilva")
        cli(*compose, "restart", "reader", env=env)
        cli(*compose, "up", "-d", "--no-build", "--wait", "reader", env=env)
        assert search("mg_estadual", "girassol") and search("ba_estadual", "madressilva")
        name, result, compose, env = start("pending", dict(old, mg_estadual="orquidea"), {"ba_estadual"})
        assert result.returncode and "source review pending" in cli(*compose, "logs", "reader", env=env)
        assert search("mg_estadual", "girassol") and not search("mg_estadual", "orquidea")
        cli(*compose, "stop", "database", env=env)
        name, result, compose, env = start("interrupted", old, old, wait=False)
        assert result.returncode == 0, result.stderr
        # Interrupt after a partial native commit and confirm the old reader is still serving.
        reader = cli(*compose, "ps", "-q", "reader", env=env)
        for _ in range(120):
            live = cli(*compose, "exec", "-T", "database", "psql", "-U", "postgres", "-Atc",
                       "SELECT count(*) FROM pg_stat_activity WHERE wait_event='PgSleep'", env=env)
            if live != "0":
                count = int(cli(*compose, "exec", "-T", "database", "psql", "-U", "postgres", "-Atc",
                                "SELECT count(*) FROM legal_text", env=env))
                assert 0 < count < 40, count
                assert search("mg_estadual", "girassol") and search("ba_estadual", "madressilva")
                cli("docker", "kill", reader)
                break
            time.sleep(0.5)
        else:
            raise AssertionError("native loader never observed before termination")
        assert search("mg_estadual", "girassol") and search("ba_estadual", "madressilva")
        cli(*compose, "stop", "database", env=env)
        name, result, compose, env = start("second", dict(old, ba_estadual="manjericao"), old)
        if result.returncode:
            raise RuntimeError(result.stderr + cli(*compose, "logs", "reader", env=env))
        activate(name)
        assert search("mg_estadual", "girassol") and search("ba_estadual", "manjericao") and not search("ba_estadual", "madressilva")
        print("Pending source rejected, interrupted native load preserved prior service, independent source refreshed.")
    except Exception:
        for compose, env in generations:
            print(cli(*compose, "logs", "--tail", "6", "reader", env=env), flush=True)
        print(cli("docker", "logs", "--tail", "10", edge), flush=True)
        raise
    finally:
        for compose, env in reversed(generations):
            subprocess.run([*compose, "down", "-v"], env=env, capture_output=True)
        subprocess.run([*model, "down", "-v"], capture_output=True)
        subprocess.run(["docker", "rm", "-f", edge], capture_output=True)
        subprocess.run(["docker", "network", "rm", edge], capture_output=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("postgres")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        exercise(args.image, args.postgres, Path(tmp))
