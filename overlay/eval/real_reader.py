"""Run X6 with python -m overlay.eval.real_reader (Docker, PyYAML).

The oracle is the snapshot's legal_text catalogue. Retrieval is the reader's
unfiltered first five article hits. A hit requires the BR act's exact slug.
The Senate negative controls come from the frozen 2025 annual list.
"""

import argparse
import csv
import io
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DB = "jl-plan2-benchmark-snapshot-db"
WEB = "jl-plan2-benchmark-web"
PREFIXES = {
    "federal": ("urn:lex:br:federal:",),
    "sp_estadual": ("urn:lex:br;sao.paulo:estadual:", "urn:jl:sp_estadual:"),
    "sp_municipal": ("urn:jl:sp_municipal:",),
    "cvm": ("urn:jl:cvm:",),
}


def classify(coverage, expected, hits, error):
    if not coverage:
        return "missing_unit"
    if error:
        return "reader_error"
    if expected is None:
        return "false_positive" if hits else "correct_empty"
    return "hit" if ("BR", expected) in hits else "miss"


def catalogue():
    result = subprocess.check_output(
        [
            "docker",
            "exec",
            "-e",
            "PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=30000",
            DB,
            "psql",
            "-X",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-c",
            "COPY (SELECT text_uid,slug FROM legal_text WHERE jurisdiction='BR') TO STDOUT WITH CSV",
        ],
        text=True,
    )
    acts = dict(csv.reader(io.StringIO(result)))
    counts = Counter()
    for uid in acts:
        source = next(
            (s for s, prefixes in PREFIXES.items() if uid.startswith(prefixes)), None
        )
        if not source:
            raise ValueError(
                f"Classify new snapshot namespace before reporting coverage: {uid}"
            )
        counts[source] += 1
    if not counts:
        raise ValueError("Empty benchmark catalogue")
    return acts, counts


def cases():
    questions = yaml.safe_load((ROOT / "eval/questions.yaml").read_text())["questions"]
    gold = {q["id"]: q for q in questions}
    for key, unit, source, tier, paraphrase in [
        (
            "Q-01",
            "BR",
            "federal",
            "A",
            "Comprei pela internet e me arrependi. Onde leio sobre desistir da compra?",
        ),
        (
            "Q-08",
            "SP",
            "sp_estadual",
            "A",
            "Que regras o governo paulista segue ao decidir um processo administrativo?",
        ),
        (
            "Q-15",
            "São Paulo (capital)",
            "sp_municipal",
            "outside_plan",
            "Qual norma orienta o crescimento urbano da capital paulista?",
        ),
        (
            "Q-22",
            "BR",
            "cvm",
            "C",
            "Onde leio as regras para constituir e administrar fundos de investimento?",
        ),
    ]:
        for kind, question in [
            ("original", gold[key]["question"]),
            ("paraphrase", paraphrase),
        ]:
            yield unit, source, tier, kind, question, gold[key]["expected_citations"][0]
    yield (
        "SP",
        "sp_estadual",
        "B",
        "reference",
        "Onde encontro o Decreto paulista 926 de 1901?",
        "urn:lex:br;sao.paulo:estadual:decreto:1901-07-23;926",
    )
    for tier, label, uid in [
        ("A", "da Lei Federal 15.321/2025", "urn:lex:br:federal:lei:2025-12-31;15321"),
        (
            "B",
            "do Decreto Federal 12.809/2025",
            "urn:lex:br:federal:decreto:2025-12-31;12809",
        ),
    ]:
        yield "BR", "federal", tier, "absent", f"Onde encontro o texto {label}?", uid
    for state in json.loads((ROOT / "manifests/state-sources.json").read_text()):
        uf = state["uf"]
        if uf != "SP":
            question = (
                "Onde encontro a Lei Orgânica do Distrito Federal?"
                if uf == "DF"
                else f"Onde encontro a Constituição estadual de {uf}?"
            )
            yield uf, state["legislature_host"], "A", "state", question, None


# The loopback GET runs inside the named reader. Teaser suppresses user search
# history. Check its configured database before issuing any request.
READER = """
import json, os, sys
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen
from urllib.error import HTTPError, URLError

db = urlsplit(os.environ["LIBREJUSTICE_DB_URL"])
if (db.hostname, db.path) != (sys.argv[1], "/postgres"):
    sys.exit("Reader does not point to benchmark snapshot")
for question in json.load(sys.stdin):
    params = urlencode(dict(query=question, limit=5, context="teaser", mode=sys.argv[2]))
    try:
        with urlopen("http://127.0.0.1:3000/internal/search-textes?" + params, timeout=35) as response:
            data = json.load(response)
        hits = [(h["jurisdiction"].upper(), h["code"]) for h in data["hits"]]
        print(json.dumps([hits, None]), flush=True)
    except HTTPError as e:
        print(json.dumps([[], f"HTTP {e.code}"]), flush=True)
    except (URLError, TimeoutError, ValueError, KeyError, TypeError) as e:
        print(json.dumps([[], str(e)]), flush=True)
"""


def run(mode):
    acts, counts = catalogue()
    rows = list(cases())
    raw = subprocess.check_output(
        ["docker", "exec", "-i", WEB, "python", "-c", READER, DB, mode],
        input=json.dumps([r[4] for r in rows]),
        text=True,
    )
    groups = defaultdict(Counter)
    reader_counts = defaultdict(Counter)
    results = []
    for row, line in zip(rows, raw.splitlines(), strict=True):
        unit, source, tier, kind, query, uid = row
        hits, error = json.loads(line)
        hits = [tuple(hit) for hit in hits]
        expected = acts.get(uid)
        if kind == "absent" and uid in acts:
            outcome = "negative_control_present"
        elif counts[source] and kind != "absent" and not expected:
            outcome = "missing_act"
        else:
            outcome = classify(counts[source], expected, hits, error)
        key = unit, source, tier
        groups[key][outcome] += 1
        behavior = "error" if error else ("nonempty" if hits else "empty")
        reader_counts[key][behavior] += 1
        results.append(
            {
                "unit": unit,
                "source": source,
                "tier": tier,
                "kind": kind,
                "query": query,
                "uid": uid,
                "expected_slug": expected,
                "hits": hits,
                "error": error,
                "outcome": outcome,
            }
        )
    return {
        "mode": mode,
        "catalogue": counts,
        "results": results,
        "breakdown": [
            {
                "unit": u,
                "source": s,
                "tier": t,
                "outcomes": c,
                "reader": reader_counts[u, s, t],
            }
            for (u, s, t), c in groups.items()
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("auto", "lexical"), default="auto")
    print(json.dumps(run(parser.parse_args().mode), indent=2, ensure_ascii=False))
