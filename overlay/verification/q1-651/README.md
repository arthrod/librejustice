# Q1 publisher samples, 6 December 2026

The local run selected 2,625 publisher records. Fifteen have historical full text. The existing Acre collector independently fetched one other sampled act, Law 502/1973, at 05:20:53 UTC. Its frozen row has metadata only. Every tier therefore has zero comparable pairs and a null mismatch fraction. All four runs were offline. Existing ALESP, SAPL and RJ acquisition jobs were observed on this machine. The Paraná acquisition ledger reports an HTTP 403 stop. This sampler makes no publisher requests.

| Publisher and frozen scope | Tier A population / draw | Tier B | Tier C | Populated strata / singletons / empty cells | Selected historical / fresh texts |
|---|---:|---:|---:|---:|---:|
| Federal Senate, nine annual lists | 2,901 / 400 | 8,244 / 400 | 3,931 / 400 | 87 / 16 / 705 | 0 / 0 |
| Acre SAPL, complete frozen NormaJuridica catalogue | 2,366 / 400 | 0 / 0 | 1,370 / 400 | 19 / 4 / 191 | 1 / 1 |
| Rio de Janeiro, sixteen ascending ordinary-law pages | 225 / 225 | 0 / 0 | 0 / 0 | 2 / 1 / 4 | 14 / 0 |
| Paraná, 58 annual ordinary-law pages | 17,724 / 400 | 0 / 0 | 0 / 0 | 9 / 1 / 18 | 0 / 0 |

The independent recount used publisher identifiers in the raw list captures. The federal lists contain 15,123 entries and 15,076 distinct acts from 1891, 1920, 1946, 1970, 1990, 2005, 2015, 2020 and 2025. The bundled historical acquisition has three full texts, all outside this draw. Acre's 38 pages contain 3,736 distinct IDs. Its historical ingest excludes a bill that remains in the publisher draw. SAPL ID 2096 has publisher year 200 and occupies the unknown-decade stratum.

Rio's pages contain 240 entries with 15 overlaps. The next publisher offset is 225. One entry lacks a dated, numbered identity. Paraná has 17,725 entries and 17,724 distinct IDs across 1968–2026, with 2020 absent. Conflicting portal ID 258039 occupies an unknown-decade seat. The 1997 list has headings for 4140 and 4679 with printed years 1199 and 1197. Both remain in the 1190s stratum and one was drawn. Both state catalogues cover ordinary laws only. Empty cells count combinations of A/B/C and the decades and publisher types observed within that source. Out-of-scope years and types have unknown populations.

## Reproduce the run

Run the historical comparison with the parser and captures from the cohort commit. Later imports can add full texts and correct dates for the same sampled identifiers. From the repository root in the overlay Python environment:

```sh
checkout=$(mktemp -d)
git archive 21ebd67056430567a5c527cb21f1bd520bed5ebe overlay | tar -x -C "$checkout"
cd "$checkout" || exit 1
out=$(mktemp -d)
python -m overlay.ci.q1_publishers ac --output "$out/ac" \
    --observations overlay/verification/q1-651/observations \
    --since 2026-12-06T05:19:00Z --until 2026-12-06T05:27:00Z
diff -r overlay/verification/q1-651/ac "$out/ac"
for source in federal rj pr; do
    python -m overlay.ci.q1_publishers "$source" --output "$out/$source" || exit 1
    diff -r "overlay/verification/q1-651/$source" "$out/$source" || exit 1
done
python -m pytest -q overlay/ci/tests/test_q1*.py overlay/ci/tests/test_alesp_sample.py
```

The default seed is `librejustice-q1-651-v1` across sources and freezes. The sampler reuses the [ALESP allocation and ranking](../../ci/alesp_sample.py). Each populated decade/type stratum gets one seat, with the remaining seats allocated by population per seat. A tier smaller than 400 is a census. New or removed identities may change the seats under the same seed. The original [ALESP receipt and archive](../q1-533/README.md) retain their historical inventory-hash seed.

Each source directory includes ordered identifiers, tier, decade, publisher type, historical text evidence, observation disposition and measurement status in `sample.jsonl`. The report records input checksums, canonical frame and draw hashes, the sample file digest and population, allocation and outcomes by tier and stratum. A null fraction means zero verified pairs. The measured fraction, when available, uses only verified pairs. Compare the draw hash across measurement runs and the frame hash across freezes.

Use `--inventory DIRECTORY` for another verified publisher freeze in the same layout. Paraná accepts an independently pinned replacement receipt ledger with `--pr-ledger-sha256 SHA256` and the same ledger and tar member naming convention. For the optional federal pilot baseline pass `--federal-snapshot PATH/TO/federal.jsonl`; its checksum and publisher linkage are verified against the committed pilot ledger.

## Replay independent observations

Pass `--observations DIRECTORY --since ISO_DATETIME --until ISO_DATETIME` with timezone-aware bounds. Use an archive from a trusted independent recording client. The archive holds one network GET as `<source>/<local-publisher-id>.har` and the decoded body SHA-256 in an adjacent `.sha256` file. Record the original response bytes as base64, headers, publisher HTTP Date, timings and server IP. Replaying historical blobs or exporting them into a new HAR cannot establish a new observation. The recorder and acquisition provenance are part of the trust boundary.

The committed Acre observation uses the existing issue 645 collector's request and response journal. The receipt and raw response are under `observations/ac/`. Its independent review covers the signed act and the entire three-page budget annex. The frozen SAPL page hash, publisher ID 1513, act number and date, raw DOC hash and reviewed transcription hash must agree. The collector recorded the HTTP request separately from its historical inventory acquisition. The Q1 measurement only reads that evidence. This collector records its own network request and response. Its journal does not expose intermediary cache headers.

The verifier checks the request, response, identity, time and body. RJ and Paraná require a verified act heading, number, full date and text section. Full-text comparisons also check the historical edition. A dated Paraná catalogue row can establish identity for an independent act body when historical text is missing. Federal and Acre can reuse a verified extraction only after a new official edition response matches the pinned historical body digest. Changed bodies require independent extraction. An unrecorded historical acquisition time cannot establish chronology. Missing, rejected and historical-only evidence stays outside the comparison denominator. Normalization uses Unicode NFC and whitespace.
