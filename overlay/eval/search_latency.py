"""Measure repeat-query latency for the Brazilian reader's initial law hits.

Example: python3 overlay/eval/search_latency.py 32795 --source sp_estadual
Use identical arguments and corpus for both revisions. Samples include the
first request and any subsequent cache hits. Counts/facets are a separate API.
"""

import argparse
from http.client import HTTPConnection
import json
from math import ceil
from time import perf_counter_ns
from urllib.parse import urlencode


def benchmark(queries, source, rounds, fetch, *, mode=None):
    samples = {"unscoped": [], "filtered": []}
    for _ in range(rounds):
        for query in queries:
            for label, rows in samples.items():
                params = {"query": query, "home": "br"}
                if mode:
                    params["mode"] = mode
                if label == "filtered":
                    params["source"] = source
                elapsed, hits = fetch(params)
                if not hits:
                    raise ValueError(f"{label} query {query!r} returned no hits")
                if label == "filtered" and any(hit["source"] != source for hit in hits):
                    raise ValueError(f"source filter failed for {query!r}")
                rows.append({"query": query, "ms": elapsed, "hits": len(hits)})
    result = {}
    for label, rows in samples.items():
        times = sorted(row["ms"] for row in rows)
        result[label] = {"p95_ms": times[ceil(0.95 * len(times)) - 1], "samples": rows}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int, help="local reader HTTP port")
    parser.add_argument("--source", default="sp_estadual")
    parser.add_argument("--query", action="append", help="repeat to supply the workload")
    parser.add_argument("--mode", choices=("lexical", "hybrid", "semantic"))
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    queries = args.query or ["educação", "saúde", "transporte", "orçamento"]

    def fetch(params):
        path = "/internal/search-textes?" + urlencode(params)
        conn = HTTPConnection("127.0.0.1", args.port, timeout=120)
        try:
            start = perf_counter_ns()
            conn.request("GET", path)
            response = conn.getresponse()
            body = response.read()
            elapsed = (perf_counter_ns() - start) / 1_000_000
            if response.status != 200:
                raise RuntimeError(f"{path} returned HTTP {response.status}")
            return elapsed, json.loads(body)["hits"]
        finally:
            conn.close()

    results = benchmark(queries, args.source, args.rounds, fetch, mode=args.mode)
    print(json.dumps({"source": args.source, "mode": args.mode or "default", "results": results}, ensure_ascii=False))


if __name__ == "__main__":
    main()
