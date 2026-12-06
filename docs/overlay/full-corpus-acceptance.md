# Full corpus and upstream functionality

[Issue 104](https://github.com/arthrod/librejustice/issues/104) extends the pilot acceptance criteria in `PLAN(1).md`. The earlier [pilot ledger](feature_list.json) records the 71 checks on that candidate. The new deployment must still pass them.

## Source completeness

Reconcile each publisher's complete inventory to its captured documents. Preserve duplicate publisher entries and compare distinct act IDs separately. For each act retain the source URL, exact acquired bytes, digest and retrieval time. Check the identity of the act against the publication before accepting the body. Keep articles, unnumbered operative provisions, amendments and published annexes. A summary, index page, blank scan or cross-reference leaves the act outstanding. A successful fetch establishes acquisition; extraction and native indexing each require a separate check.

The baseline contains 268,629 distinct acts. Of these, 266,818 lacked full text. Two municipal index entries were duplicates. The four baseline inventories must be retained separately from subsequent imports so missing IDs can be detected after a refresh.

| Source | Publisher entries | Distinct acts | Initially metadata only |
| --- | ---: | ---: | ---: |
| Federal | 790 | 790 | 778 |
| São Paulo state | 181,360 | 181,360 | 181,354 |
| São Paulo city | 84,693 | 84,691 | 84,686 |
| CVM | 1,788 | 1,788 | 0 |

Run the following against the current stores and the independently preserved inventory before accepting an import. Both directories contain one JSONL file per source and ingestion reports in `reports/`. Use a fresh output path for every run. The command exits nonzero if coverage is incomplete. It checks identities, body presence, capture declarations and counts. Compare stored hashes with the original acquired bytes and inspect extraction separately.

```sh
python3 -m overlay.ci.full_content "$CURRENT_STORE" "$BASELINE_STORE" \
  --gaps "$RUN_DIRECTORY/full-content-gaps.jsonl"
```

## Native deployment and feature checks

Import the accepted corpus into the native PostgreSQL deployment. Reconcile native document IDs, complete bodies and article versions to the normalized store. Repeat the import and verify replacements, additions and stable identities. Verify actual results through the browser, authenticated REST and remote MCP on the deployed image. Load and exercise the shipped browser assets after recreating its container.

Use the upstream README, reader navigation, published API and MCP tool lists, CLI commands, and deployment tasks as the feature inventory. Exercise the original search modes and filters, dated articles, case law, journals and notices, entity directory, citation links, redaction and document tools, summaries, authentication and synchronization. Record the exact feature, input, source data, expected result, observed result and deployment revision. A route returning an empty result or a credential prompt is insufficient evidence for an operation that requires a matching document or an authenticated user. Keep provider-dependent checks outstanding until exercised with the appropriate backend.

The Brazilian lawyer review remains the public release gate.

## X7 capacity baseline before Wave 1

Issue #491 measures two local artifacts independently. The normalized snapshot is
`unified-updates/snapshots/20261204T140218Z-db99040b0b9f` under the local
LibreJustice data root. The PostgreSQL sample is database `postgres` in
`jl-plan2-benchmark-snapshot-db` (image `jl-upstream-108-pg`). They contain
different state populations. All counts below describe those artifacts only.

### Normalized storage

| Source | Inventory acts | Full texts | JSONL bytes | JSONL bytes / inventory act | UTF-8 body bytes / full text |
|---|---:|---:|---:|---:|---:|
| Federal sample | 790 | 790 | 17,351,573 | 21,964 | 10,027 |
| São Paulo state | 181,360 | 128,687 | 1,011,872,321 | 5,579 | 3,359 |

A binary line scan counted records and summed complete line lengths, including
newlines. Grouping by `availability` gave 886,897,338 serialized bytes for
state full texts (6,892 per record) and 124,974,983 for 52,673 metadata-only
records (2,373 each). Summing UTF-8 bytes of the top-level `text` only for
full-text records gave 432,208,652 state and 7,921,136 federal bytes. Metadata
records also carry text such as descriptions. Counting nonempty strings would
overstate state full texts by 52,673. Article representations are already in
the serialized total. Counts reconcile to the source reports and file SHA-256s
match their snapshot_sha256 fields (federal 189c3750…a66f2, state 4141571c…22c83).

### PostgreSQL allocation and read costs

| Public relation | Rows | Table bytes including TOAST and auxiliary forks | Attached index bytes | Table / index bytes per row |
|---|---:|---:|---:|---:|
| legal_text | 65,468 | 22,462,464 | 46,956,544 | 343 / 717 |
| legal_article | 410,549 | 817,299,456 | 392,110,080 | 1,991 / 955 |

Article counts grouped by source were federal 11,094 (790 distinct text UIDs),
state 37,507 (7,117), municipal 347,318 (55,773) and CVM 14,630 (1,788).
Those counts independently sum to the table counts. Municipal articles dominate
the physical average. PostgreSQL shares pages across sources. Adding
legal_toc_edge, legal_article_passage and text_publication gives 1,117,184,000
table bytes and 749,199,360 attached index bytes across five relations.
The whole database occupied 10,621,015,743 bytes, including unrelated decisions.

Reproduce the two primary allocations with this read-only query on the named
container. Use exact row counts since restored statistics can show zero.

```sql
BEGIN READ ONLY;
SELECT 'legal_text' AS relation, count(*), pg_table_size('legal_text'),
       pg_indexes_size('legal_text') FROM public.legal_text
UNION ALL
SELECT 'legal_article', count(*), pg_table_size('legal_article'),
       pg_indexes_size('legal_article') FROM public.legal_article;
ROLLBACK;
```

Single psql timings, in order, were 21 ms to group legal_text by jurisdiction,
4.315 s to group articles by source, and 479 ms for the subsequent article
count. A single Python streaming JSON decode and byte-count pass took 0.18 s
federal and 10.53 s state, with 230,162,432 bytes peak reader RSS across both.
Cache state was uncontrolled. Docker reported 844.1 MiB after the queries on
a 15.66 GiB VM, with no container memory cap. PostgreSQL settings were
4009 MB shared_buffers and 40 MB work_mem. This observation gives neither
peak import RSS nor memory required under concurrent search.

### Planning scenarios for federal plus 27 units

For sensitivity, assume 50,000–200,000 inventory acts per unit, 70–100%
with text, and 5–14 articles per stored text (the two observed source means
are 5.27 and 14.04). These are workload assumptions, not inventory bounds.
Holding federal fixed at the measured sample gives the following rounded
decimal GB. Replace the 790-act term when a larger federal inventory lands.

| Component for one generation | Low | High | Calculation |
|---|---:|---:|---|
| State JSONL plus sampled federal JSONL | 7.5 GB | 37.2 GB | 27 × acts × (full fraction × 6,892 + remaining fraction × 2,373) + 17,351,573 |
| Two native tables and their indexes | 14.95 GB | 228.5 GB | (27 × acts × full fraction + 790) × 1,060 + (27 × acts × full fraction × articles + 11,094) × 2,946 |

Two simultaneous copies of these components alone require roughly 45–532 GB.
Budget the other relations, raw captures, PDFs/OCR, WAL, index-build scratch,
backups and free-space reserve separately. Their scaling and retention are open.
A larger federal corpus also adds cost. With comparable text lengths, each
additional 1,000 full federal acts adds about 22 MB serialized and 42 MB in
the two native relations at 14 articles per act.

At the measured state scan rate, one serial pass over 1.35–5.4 million
state records of similar size takes roughly 1.3–5.2 minutes. As a separate
nightly fetch scenario, 0.1–1% changed across those endpoints means
1,350–54,000 requests assuming one request per changed act. At an assumed
aggregate one request/second this component alone takes 23 minutes–15 hours.
Discovery, permitted publisher rates, retries, attachment fetches, OCR,
import, index maintenance and atomic cutover can dominate. Neither figure
times an end-to-end refresh. For RAM, use 8–16 GiB as a trial range around
the observed VM configuration, and measure high-water usage during overlapping
import and search before choosing a host.

**At the #491 baseline**, MG, RJ, BA, PR and RS still lacked Wave 1
measurements. The production acceptance criteria called for frozen inventories,
full federal scope, and measurements of a full import and representative nightly deltas including
index builds, WAL, staging disk, peak memory and elapsed time through cutover.
A hosting change depends on measured peaks versus the host budget and nightly
window. This baseline establishes neither a required upgrade nor adequate
production headroom.

### Wave 1 measurements

[Issue #609 measurements and reproduction instructions](../benchmarks/wave1/README.md)
extend the #491 baseline with isolated imports, historical snapshot replacement,
and repeated native PostgreSQL deltas. Use the source and phase denominators in
that report when sizing a deployment.
