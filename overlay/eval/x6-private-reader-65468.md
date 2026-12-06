# X6 private-reader retrieval comparison

Both modes ran the same 37 unfiltered queries on the same native reader. The independent oracle is the frozen baseline’s question, expected UID and BR slug. The catalog contained 65,468 acts with UID/slug MD5 `16e157e6c40e326e858241f515e83336` before and after each run. Each request used the first five article hits in returned order, including repeated acts.

The paired evidence contains both full runs, including the query text, expected IDs, returned modes, ordered act slugs and article keys, elapsed milliseconds and error bodies. [Download the JSONL](x6-private-reader-65468.jsonl)

| Requested mode | Positive hit@5 | Paraphrase hit@5 | Absent-act controls (2) | Missing-state queries (26) | Errors (all 37) | Returned modes | Median / p95 / max (ms) |
|---|---|---|---|---|---|---|---|
| lexical | 2/9 | 0/4 | nonempty 2 | nonempty 26 | 1 | lexical 36 | 8,869.4 / 34,371.5 / 35,060.2 |
| auto | 3/9 | 2/4 | nonempty 2 | nonempty 26 | 4 | hybrid 26, lexical 7 | 6,115.7 / 35,204.2 / 35,296.6 |

Latency includes errors. The 95th percentile uses nearest rank. Missing-state rows retain their catalogue outcome even when the reader returns an error.

## Paired positive rankings

| Source | Tier | Query variant | Expected UID | Lexical | Auto |
|---|---|---|---|---|---|
| federal | A | original | `urn:lex:br:federal:lei:1990-09-11;8078` | rank 1 | reader error |
| federal | A | paraphrase | `urn:lex:br:federal:lei:1990-09-11;8078` | miss | rank 4 |
| sp_estadual | A | original | `urn:lex:br;sao.paulo:estadual:lei:1998-12-30;10177` | miss | reader error |
| sp_estadual | A | paraphrase | `urn:lex:br;sao.paulo:estadual:lei:1998-12-30;10177` | miss | reader error |
| sp_municipal | outside_plan | original | `urn:jl:sp_municipal:lei:2014-07-31;16050` | miss | miss |
| sp_municipal | outside_plan | paraphrase | `urn:jl:sp_municipal:lei:2014-07-31;16050` | reader error | reader error |
| cvm | C | original | `urn:jl:cvm:resolucao:2022-12-23;175` | rank 5 | rank 5 |
| cvm | C | paraphrase | `urn:jl:cvm:resolucao:2022-12-23;175` | miss | rank 1 |
| sp_estadual | B | reference | `urn:lex:br;sao.paulo:estadual:decreto:1901-07-23;926` | miss | miss |

## Absent-act controls

| Expected absent UID | Tier | Lexical | Auto |
|---|---|---|---|
| urn:lex:br:federal:lei:2025-12-31;15321 | A | false positive | false positive |
| urn:lex:br:federal:decreto:2025-12-31;12809 | B | false positive | false positive |

## Source and tier

Ranking agreement compares the ordered (jurisdiction, act slug, article key) tuples across modes. Pairs with a reader error are unavailable. Across all 37 pairs, different 26, identical 7, unavailable 4.

| Unit | Source | Tier | Cases | Lexical outcome (behavior) | Earlier auto outcome (behavior) | Earlier ranked lists | Metal auto outcome |
|---|---|---|---|---|---|---|---|
| BR | federal | A | 3 | false_positive 1, hit 1, miss 1 (nonempty 3) | false_positive 1, hit 1, reader_error 1 (error 1, nonempty 2) | different 2, unavailable 1 | false_positive 1, hit 2 |
| SP | sp_estadual | A | 2 | miss 2 (nonempty 2) | reader_error 2 (error 2) | unavailable 2 | hit 2 |
| São Paulo (capital) | sp_municipal | outside_plan | 2 | miss 1, reader_error 1 (error 1, nonempty 1) | miss 1, reader_error 1 (error 1, nonempty 1) | identical 1, unavailable 1 | miss 2 |
| BR | cvm | C | 2 | hit 1, miss 1 (nonempty 2) | hit 2 (nonempty 2) | different 1, identical 1 | hit 2 |
| SP | sp_estadual | B | 1 | miss 1 (nonempty 1) | miss 1 (nonempty 1) | identical 1 | miss 1 |
| BR | federal | B | 1 | false_positive 1 (nonempty 1) | false_positive 1 (nonempty 1) | identical 1 | false_positive 1 |
| AC | www.al.ac.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | identical 1 | missing_unit 1 |
| AL | www.al.al.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | identical 1 | missing_unit 1 |
| AM | www.aleam.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| AP | al.ap.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| BA | www.al.ba.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| CE | www.al.ce.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| DF | www.cl.df.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| ES | www.al.es.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | identical 1 | missing_unit 1 |
| GO | portal.al.go.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| MA | www.al.ma.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| MG | www.almg.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| MS | www.al.ms.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| MT | www.al.mt.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| PA | alepa.pa.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| PB | www.al.pb.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| PE | www.alepe.pe.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| PI | www.al.pi.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| PR | www.assembleia.pr.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| RJ | www.alerj.rj.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| RN | www.al.rn.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| RO | www.al.ro.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| RR | al.rr.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| RS | www.al.rs.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| SC | www.alesc.sc.gov.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| SE | al.se.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |
| TO | www.al.to.leg.br | A | 1 | missing_unit 1 (nonempty 1) | missing_unit 1 (nonempty 1) | different 1 | missing_unit 1 |

## Timed errors

| Mode | Case | Source | Tier | Variant | Elapsed (ms) | Reader error |
|---|---|---|---|---|---|---|
| lexical | 6 | sp_municipal | outside_plan | paraphrase | 35,060.220 | TimeoutError: timed out |
| auto | 1 | federal | A | original | 35,140.171 | TimeoutError: timed out |
| auto | 3 | sp_estadual | A | original | 35,081.128 | TimeoutError: timed out |
| auto | 4 | sp_estadual | A | paraphrase | 35,296.579 | TimeoutError: timed out |
| auto | 6 | sp_municipal | outside_plan | paraphrase | 35,204.203 | TimeoutError: timed out |

## Reproducing the measurement

Run the modes serially from the repository root with PyYAML installed. This run measured lexical first, then auto, on one private reader. The elapsed times include reader startup effects on the first search, database/cache warmth and competing host load. Use the timings as observations of this run.

```sh
python3 -m overlay.eval.real_reader --web jl-682-x6-reader --mode lexical > lexical.json
python3 -m overlay.eval.real_reader --web jl-682-x6-reader --mode auto > auto.json
```

- The private reader used the baseline image `sha256:1e466877745dc627d4889826ecc8bbe98fe7018604dce9af27613457bacb6257` and mounted native `lj-server` SHA-256 `8e25ed52ba0f4ba769ac7d5aefc58cea1175c23b5caf11fa060eba33cbf2aba5`. All host mounts were read-only. It listened on container loopback and used the `postgres` database on `jl-plan2-benchmark-snapshot-db` with `options=-c%20default_transaction_read_only%3Don`. The snapshot held 53,748 passage rows and its vector index was ready and valid.
- The host ran llama.cpp b11277 (`eae11d221`) on Apple M5 Pro Metal with all 29 layers offloaded. The existing Qwen3-Embedding-0.6B F16 GGUF matched the repository's pinned SHA-256 `421a27e58d165478cc7acb984a688c2aa41404968b0203e7cd743ece44c54340` for publisher revision `370f27d7550e0def9b39c1f16d3fbaa13aa67728`. It used last-token pooling, one slot, three threads and a 4,096-token context. [Model pin](../docker/fetch-embedding-model) · [Query service configuration](../docker/embed.yml)
- The model listened on host loopback. A dedicated Docker relay with no published ports served `http://jl-682-query:8080/v1/embeddings`. Both `JL_QUERY_EMBED_URL` and the native reader's `LIBREJUSTICE_EMBED_URL` pointed there, with `LIBREJUSTICE_EMBED_BACKEND=openai-http`. The private network probe returned 1,024 finite values in 85 ms. Its float32 little-endian vector digest matched the host probe (`52771ed7aa87a1f9671192c5fcd87f8d0ad582d9aed7f853191a21eb193c9d29`). A separate probe from the reader itself returned 1,024 values with L2 norm 1.000000013.
- The unmodified reader enforced its five-second embedding timeout. The baseline HTTP client retained its 35-second deadline. Each mode submitted each question once. A successful auto response records the reader's own `queryMode`; a hybrid response alone does not attribute any individual article to the vector search.

## Native Metal query embeddings

The additional [37-query automatic-mode run](x6-metal-auto-65468.json) used the native macOS ARM64 llama-server b11277 with the query endpoint reached from the reader through Docker. All 37 queries, their order, the expected UIDs and slugs, the catalogue counts and the before/after catalogue fingerprints matched the earlier comparison.

| Measurement | Earlier automatic run | Metal automatic run |
| --- | ---: | ---: |
| Positive questions with the expected act in the first five article hits | 3/9 | 6/9 |
| Paraphrases with the expected act in the first five | 2/4 | 3/4 |
| Responses reporting hybrid mode | 26/37 | 37/37 |
| Client errors | 4 | 0 |
| Median client time | 6.116 s | 1.420 s |
| 95th percentile client time | 35.204 s | 8.013 s |

Both absent-act controls returned results. The 26 missing-state queries still address jurisdictions outside the evaluation database. The two runs occurred at different times on a shared host, so this comparison measures the observed reader behavior under each configuration. It cannot isolate the contribution of the embedding backend to ranking or latency.
