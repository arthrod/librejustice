# F4 · Independent federal publication audit

**The frozen candidate counted 13 demonstrably incomplete publications as full.** A local replay demoted all 13 and corrected five additional article-index overcounts. Some full candidates still lack sufficient original-publication evidence. The 400-act zero-truncation acceptance criterion remains open.

## Population and draw

The frame comprised all 790 distinct canonical act IDs in the December 3 federal pilot candidate, including partials. Before inspecting individual outcomes, we ranked the IDs by SHA-256 of the UTF-8 string `librejustice/673/f4/v1`, a NUL byte and the UTF-8 canonical ID, breaking ties by ID. The first 400 are committed in rank order in [sample.txt](sample.txt). The loader checks the full candidate and ledger against the historical pins, verifies the identical 790-ID frame and recomputes the draw on every run. There were no replacements.

The selection spans October 25, 1966 through August 14, 2018. Of the 400 acts, 390 date to 1988. It includes 365 decrees, 18 decree-laws, 13 laws, three legislative decrees and the Constitution. There were 385 original and 15 compiled primary editions. All 405 archived editions named in the sampled ledger had matching capture digests. Thirteen compiled primaries lacked an archived original. Two had a separate archived original, which the audit compared with its own edition candidate. Neither original can validate the text of the compilation. The nationwide federal denominator is unknown.

## Results for the 400 sampled acts

| Independent assessment | Frozen full | Frozen partial | Corrected full | Corrected partial |
| --- | ---: | ---: | ---: | ---: |
| Matched archived original and checked references | 262 | 0 | 266 | 0 |
| Demonstrably incomplete attachment | 13 | 48 | 0 | 61 |
| Extra indexed articles | 5 | 0 | 0 | 0 |
| Inconclusive with a comparable original | 42 | 15 | 43 | 15 |
| Original missing | 13 | 0 | 13 | 0 |
| Primary is a different edition from the archived original | 2 | 0 | 2 | 0 |
| **Total** | **337** | **63** | **324** | **76** |

The corrected sample has 58 full acts for which original-publication completeness remains unresolved. The comparison found zero confirmed truncations among the 324 still counted full. It established a match for 266. Each act appears once per replay in the table. Row-level evidence preserves overlapping findings.

## Reproduced defects

| Sampled decrees | Archived evidence and reproduced failure | Local replay |
| --- | --- | --- |
| 95.689 | Article 1 requires Annexes I and II. The original ends at the signatures. Both schedules are absent. | Partial |
| 95.936, 95.974, 96.028, 96.237, 96.238 | A printed table marker is followed immediately by the next annex or the depositary clause. The candidate contains the marker and no corresponding cells or reviewed supplement. | Partial |
| 95.680, 95.691, 95.712, 95.725, 95.743 | The decree explicitly appends a copy of a protocol. Only signatures follow the dateline. | Partial |
| 95.857, 95.732 | The decrees approve accompanying statutes or issue an accompanying regulation. Each archive ends after signatures, before the promised instrument. | Partial |
| 95.659, 95.803, 95.875, 95.893, 96.164 | The original places replacement provisions inside an opening and closing quotation. The index assigned extra article rows to the quoted provisions. The entire quotation belongs to the introducing article. | Index corrected, publication text retained |

The parser rules use printed language, article context and document structure. Across the 790-row replay, full classifications fell from 667 to 642. Only the selected 400 received the independent comparison. The accompanying rectification in Decreto 95.699, the printed regulation in 96.044 and the statutes in 96.227 provide positive controls.

## Reading the evidence

[audit.jsonl](audit.jsonl) has one record per selected ID. It retains edition URLs and digests, source locators, comparison results, last operative lines, table-cell counts and digests, matched references, defects and outstanding gaps. The `corrected` object contains the new classification and assessment, plus any changed evidence fields. [audit-summary.json](audit-summary.json) reconciles the counts and pins both inputs and outputs.

The body checker traverses a libxml2 DOM and derives headings, their order, operative endpoints and cell positions from the publication. It compares the independent source character stream with the stored candidate body and the article spans with the stored article rows. A second reader inventories printed annexes, accompanying instruments, image/object references, linked facsimiles and publisher placeholders. It checks inline material and recognized reviewed facsimile passages, and leaves ambiguous references, unverified transcripts and unresolved supplements open. The checks do not rerun the production parser to generate an expected result.

A match describes the available archived edition. Text-stream agreement tests cell contents and order under whitespace normalization. It cannot establish visual reading order, recover an unmarked page omission or independently transcribe a scan. The ledger also records unavailable alternate publications. Partial acts remain in the denominator even where their surviving text matches.

## Offline reproduction

Use Python with PyYAML, jsonschema and lxml. The following commands assume the verified historical replay is available at `/tmp/federal-pilot-588-reproduced`. To regenerate it, run the [historical replay](../README.md#reproduction) at the pinned pre-F4 revision. Choose a fresh directory for the corrected replay.

```sh
data="$HOME/_data/librejustice"
python -m overlay.ingest.parsers.federal.pilot_ledger \
  "$data/verified-stores/federal-complete" "$data/pilot-captures/federal" \
  "$data/federal-annexes" /tmp/f4-corrected
python -m overlay.ingest.parsers.federal.truncation_audit \
  /tmp/federal-pilot-588-reproduced "$data/pilot-captures/federal" \
  "$data/federal-annexes" /tmp/f4-check --corrected-replay /tmp/f4-corrected
diff /tmp/f4-check/audit-summary.json overlay/inventories/federal/pilot/f4/audit-summary.json
diff /tmp/f4-check/audit.jsonl overlay/inventories/federal/pilot/f4/audit.jsonl
```
