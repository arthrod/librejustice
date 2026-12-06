# São Paulo Q1 fresh-text comparison

Issue 533 uses the existing ALESP sample of 400 acts per tier. The draw covers 115 populated tier, decade and act-type combinations in the inventory of 181,360 acts. The inventory's uncompressed SHA-256 seeds the draw. The join uses the publisher's `idNorma` and keeps every selection, including metadata-only acts.

The baseline is `20261204T140218Z-db99040b0b9f/sp_estadual.jsonl`, SHA-256 `4141571c3ab6f5c54d23606e19b9fbf013d92c34e8859c31c0048ccedb522c83`. The frozen XML inventory has SHA-256 `629718343b6ae7f13d4ae520b0798dde776b553e2f5186f9d08d9fbead61dedd`. The local evidence archive for this run is `/Users/arthrod/_data/librejustice/verification/q1-533`.

## Observed results

On December 6, 2026, the verifier obtained HTTP 200 responses for 1,199 selected source URLs between 04:50:32 and 05:31:59 UTC. The gazette access review excluded the remaining URL. Three robots receipts and 23 superseded catalogue-shell receipts are also archived. None contributed an act text. The canonical cohort SHA-256 is `3f8180203b523cf2c70ffe99ccc1588b6766b3d68919b26d185616398a0bab75`.

| Tier | Drawn | Verified pairs | Matches | Mismatches | Unpaired | Mismatch rate among pairs |
|---|---:|---:|---:|---:|---:|---:|
| A | 400 | 358 | 354 | 4 | 42 | 1.12% |
| B | 400 | 270 | 270 | 0 | 130 | 0.00% |
| C | 400 | 279 | 272 | 7 | 121 | 2.51% |
| Total | 1,200 | 907 | 896 | 11 | 293 | 1.21% |

Tiers A and C exceeded the Q1 threshold among comparable acts. Tier B matched on all 270 pairs, with 130 gaps. Of the 293 unpaired acts, 289 lacked verified wording on both sides. Two signed decrees yielded verified fresh text despite missing frozen text. Two frozen texts lacked a verified fresh counterpart: the terms-restricted gazette act and a publisher alteration page showing a repeal notice. Of the 896 matches, 46 compare historical documentary wording on fully repealed or invalidated acts.

All 11 mismatches involved frozen texts retaining publisher-marked deletions. For each act, the archived prior and fresh HTML agreed byte for byte after masking only the monitoring script's request identifier. An independent diagnostic extraction including the struck passages reproduced the frozen text exactly. The unstruck comparison for each remains a mismatch.

[Per-act results](results.jsonl) · [Mismatch diagnoses](manual-triage.jsonl) · [Independent audit across 115 strata](independent-audit.json) · [Tier counts](summary.json)

## Run and replay

From the repository root in the overlay Python environment, set `SNAPSHOT` to the directory containing the frozen JSONL and `ARCHIVE` to a local evidence directory.

```sh
python -m overlay.ci.q1_fresh --snapshot "$SNAPSHOT" --archive "$ARCHIVE" --fetch
python -m overlay.ci.q1_fresh --snapshot "$SNAPSHOT" --archive "$ARCHIVE"
python -m overlay.ci.q1_audit --archive "$ARCHIVE"
```

The first command requests missing receipts, checking their URLs and raw SHA-256 on resume. The second rebuilds text comparisons offline. The third independently reconciles the draw, receipts, bodies, normalized text and dispositions. Use a new archive for a new observation date. A run lock protects a single archive. Q1 processes on the same machine coordinate through a shared host lock and next-request deadline under `~/.cache/librejustice/q1/www.al.sp.gov.br/`. Coordinate other publisher jobs separately.

Each fetching process identifies the project and its contact URL, checks robots, refuses redirects and spaces request starts by at least two seconds or the publisher's longer interval. A denial or Retry-After writes a stop to both the archive and the host state. Inspect the response and publisher instructions before resuming. A transport interruption can be resumed from the last complete receipt.

## Evidence and interpretation

The archive holds the frozen sample, dated URL and HTTP receipts, SHA-256-addressed response bodies, verified extracted texts and one result per sampled act. A catalogue abstract is metadata. For a metadata-only record with a recorded public body URL, that URL supplies the fresh request target. Frozen attachments and previously downloaded source files cannot supply fresh text. The comparison checks source identity and completeness, then normalizes Unicode NFC and whitespace. Case, accents, punctuation, amounts and article ordering remain significant.

On mixed redlines, the primary comparison uses the wording left unstruck by the publisher and archives a second view with the deleted passages. Some fully repealed or invalidated original-edition pages preserve the entire act inside strike markup and leave a repeal notice outside it. A historical-documentary result identifies that view explicitly, requires evidence of a separate compilation and retains the notice as alternate evidence. It makes no finding about the law in force.

The mismatch denominator is the number of pairs of verified texts. Counts of missing frozen text, missing fresh text and both missing accompany every tier. A tier can establish the under-1% Q1 threshold only with the full draw compared. Capturing a catalogue shell or a response whose act identity cannot be established leaves a fresh-text gap.

The publisher access review and raw policy captures are under `access/` in the evidence archive. ALESP permits public consultation and its robots rules allow ordinary legislation repository paths. The Imprensa Oficial terms describe individual access and restrict retransmission. This run excludes gazette retrieval from that service. [ALESP consultation](https://www.al.sp.gov.br/leis/notificacoes/) · [ALESP open data](https://www.al.sp.gov.br/bases/) · [ALESP robots](https://www.al.sp.gov.br/robots.txt) · [Imprensa Oficial terms](https://www.imprensaoficial.com.br/TermosCondicoesUso_9_3.aspx)

## Replay of the eleven differing texts

The isolated São Paulo recovery candidate (SHA-256 `da1e66be2b696a89cdac269d36a0610b47ecdfd488aed614b3f550666d21f1a1`) retained the discrepancy on all eleven acts. For each publisher ID, direct replay through the ingestion normalizer at f55df8f9 using the digest-verified prior HTML produced the independently observed fresh text hash. The [row-level receipts](redline-replay.json) retain both hashes and the prior capture digest. This targeted replay establishes the extraction correction on those captures. The original 1,200-act audit and its 293 gaps remain recorded above.

The isolated 181,360-record candidate replaces the eleven diagnosed rows and preserves every other row byte for byte. Its SHA-256 is `e48e03dc394e2d86e804ceb7e081b6068cc579b249cb37477f71aa6c76d0fc47`. The [full-cohort audit of the regenerated candidate](regenerated-audit.json) compares the same 1,200 publisher IDs against the archived responses. All 907 comparable texts matched. The remaining 293 selections still lack a pair, so all three tier gates remain open.
