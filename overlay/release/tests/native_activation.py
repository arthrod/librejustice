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
from urllib.request import urlopen
from uuid import uuid4

from overlay.release.gate import packet

ROOT = Path(__file__).resolve().parents[3]


def cli(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, capture_output=True, **kwargs).stdout.strip()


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


def exercise(image, pg_image, root, *, repository=ROOT):
    commit = cli("docker", "run", "--rm", "--entrypoint", "cat", image, "/etc/jl-candidate")
    prefix = "jl-test-" + uuid4().hex[:10]
    edge = prefix + "-edge"
    cli("docker", "network", "create", "--internal", edge)
    generations = []
    try:
        cli("docker", "run", "-d", "--name", edge, "--network", edge, "-p", "127.0.0.1::8300",
            "caddy:2.11.4-alpine", "caddy", "run", "--resume", "--config", "/etc/caddy/Caddyfile")
        address = "http://" + cli("docker", "port", edge, "8300/tcp")
        def search(term):
            with urlopen(address + "/internal/search-textes?" + urlencode({"query": term}), timeout=15) as response:
                return json.load(response)["total"]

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
            result = subprocess.run([*compose, "up", "-d", "--no-build", *(["--wait"] if wait else []), "reader"],
                                    env=env, text=True, capture_output=True, timeout=240)
            return name, result, compose, env

        def activate(name):
            health = json.loads(cli("docker", "exec", edge, "wget", "-qO-", f"http://{name}:8300/internal/health"))
            assert health["status"] == "ok" and health["version"] == commit
            cli("docker", "exec", "-i", edge, "caddy", "reload", "--config", "-", "--adapter", "caddyfile",
                input=f":8300 {{\n reverse_proxy {name}:8300\n}}\n")

        old = {"mg_estadual": "girassol", "ba_estadual": "madressilva"}
        name, result, compose, env = start("first", old, old)
        if result.returncode:
            raise RuntimeError(result.stderr + cli(*compose, "logs", "reader", env=env))
        activate(name)
        assert search("girassol") and search("madressilva")
        name, result, compose, env = start("pending", dict(old, mg_estadual="orquidea"), {"ba_estadual"})
        assert result.returncode and "source review pending" in cli(*compose, "logs", "reader", env=env)
        assert search("girassol") and not search("orquidea")
        name, result, compose, env = start("interrupted", old, old, wait=False)
        assert result.returncode == 0, result.stderr
        # Interrupt the candidate once the native migration/import process has started.
        reader = cli(*compose, "ps", "-q", "reader", env=env)
        for _ in range(200):
            processes = cli("docker", "top", reader, "-eo", "comm")
            if "lj-ingest" in processes:
                cli("docker", "kill", reader)
                break
            time.sleep(0.05)
        else:
            raise AssertionError("native loader never observed before termination")
        assert search("girassol") and search("madressilva")
        name, result, compose, env = start("second", dict(old, ba_estadual="manjericao"), old)
        if result.returncode:
            raise RuntimeError(result.stderr + cli(*compose, "logs", "reader", env=env))
        activate(name)
        assert search("girassol") and search("manjericao") and not search("madressilva")
        print("Pending source rejected, interrupted native load preserved prior service, independent source refreshed.")
    finally:
        for compose, env in reversed(generations):
            subprocess.run([*compose, "down", "-v"], env=env, capture_output=True)
        subprocess.run(["docker", "rm", "-f", edge], capture_output=True)
        subprocess.run(["docker", "network", "rm", edge], capture_output=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("postgres")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        exercise(args.image, args.postgres, Path(tmp))
