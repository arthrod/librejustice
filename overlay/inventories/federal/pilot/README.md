# Federal pilot replay · issue 588

This ledger covers the 790 originating records in the December 3, 2026 federal pilot. The discovery archive contributed 778 records. Of these, 765 have canonical act dates from January 5 through July 6, 1988. The remaining 13 are later discoveries through November 3, 2014. The 12 additional core acts extend the overall range to December 7, 1940 through August 14, 2018. Six decrees have a corrected canonical date, with the originating ID, discovery digest and number-lookup receipt retained.

The official nationwide denominator from 1889 onward is still unknown. The 15,076 distinct Senate IDs in the separate nine-year freeze are a different population. Neither population measures the nationwide full-text rate.

## Measured result

| Senate tier | Baseline full | Candidate full | Partial with retained articles | Article rows before → after | Rows gained / lost | Full credit recovered with annex evidence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 71 | 69 | 2 | 6,927 → 6,935 | +8 / 0 | 1 |
| B | 706 | 588 | 118 | 3,328 → 3,493 | +165 / 0 | 20 |
| C | 13 | 10 | 3 | 41 → 45 | +4 / 0 | 2 |
| **Total** | **790** | **667** | **123** | **10,296 → 10,473** | **+177 / 0** | **23** |

The parser indexed 137 additional headings. Reviewed attachment transcripts contributed another 40 passages across 25 acts. Thirty-one shared article rows changed text as their boundaries were corrected. All 790 primary publication URLs and capture digests matched the baseline. The original text of each baseline row remains reproducible from the pinned store.

The 123 demotions include 117 acts with open annex receipts and six further acts where the publication itself shows missing evidence. Decreto-Lei 2.443 refers to five absent financial schedules. Decreto 95.776 refers to two absent schedules. Decretos 95.604 and 95.717 have gaps in Roman-numbered treaty articles. Decretos 95.660 and 95.823 have an article with no published number between numbered provisions. The affected text and the gap for each ID remain available. On two other budget acts, captured and reviewed schedules matched the missing annex numbers and restored full credit.

The 801 editions comprise 760 originals, 32 compilations and 9 republications. Two IDs have both an original and a compilation. The archive contains 799 pilot HTML files, all assigned, plus two additional editions from repository captures. For the primary editions, the annotation check reconciled 862 publication entries and 2,405 incoming links, retained all 4,640 recognized publisher-note markers, verified 280 commencement dates, and checked six deferred-version intervals on three articles. The status evidence supports 588 revoked acts, one revived act, and 201 unknown.

## Reproduction

The ledger and summary below pin the pre-F4 candidate. To regenerate those historical bytes, run from revision `ad16d9221bb98ccc9aa7164df58017f9738f15d1` with Python, PyYAML and jsonschema installed. The [F4 audit and corrected replay](f4/README.md) use the same 790 originating records. Choose a fresh output directory outside the three inputs.

```sh
data="$HOME/_data/librejustice"
python -m overlay.ingest.parsers.federal.pilot_ledger \
  "$data/verified-stores/federal-complete" \
  "$data/pilot-captures/federal" \
  "$data/federal-annexes" \
  /tmp/federal-pilot-reproduction \
  --check overlay/inventories/federal/pilot
```

The command reopens the frozen archive, selected HTML, Senate XML, identity lookups and annex evidence. It emits the primary candidate in `federal.jsonl` and every captured edition in `editions.jsonl`. The committed [ledger](ledger.jsonl) has one row per canonical ID. The [summary](summary.json) pins the bytes of both generated files and the ledger. With `--check`, a changed result fails before the new directory is published.

## Reading a ledger row

- `baseline` and `candidate` describe the same primary publication. Both contain an article-list digest and a body-text digest. Article differences match the published number and its occurrence in reading order, since incorporated statutes and annexes can repeat numbers.
- `replay` identifies the Senate detail, its publisher type and unavailable publication references. A missing local capture leaves that edition unverified. Edition records retain their individual URL, digest, role and article text. Republications can contain only a passage. Whole-act status is assessed at the primary observation date.
- `publication_bucket` is the HTML parser's assessment before annex verification. The final candidate retains readable partial articles under `metadata_only` whenever a gap remains. A full-text result requires the selected publication and its annex evidence to pass. Alternate editions retain their body and any outstanding edition-specific gaps.
- `annex` binds the selected edition to its archived receipt, reviewed passages and separately authenticated OCR. A reviewed article carries both the attachment and transcript digests. Unreviewed page OCR can include neighboring acts and receives no article credit.
- The annotation check compares Senate publication and amendment entries against the XML, checks the decisive whole-act status and verifies asserted commencement and deferred-version claims. The visible-note count covers recognizable amendment and repeal formulas. It is a mechanical check, with no lawyer-sample result implied.
