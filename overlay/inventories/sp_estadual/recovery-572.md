# Offline ALESP Tier A recovery, issue 572

The comparison starts with the state JSONL in unified snapshot `20261204T140218Z-db99040b0b9f`. The denominator is the 181,360 distinct publisher IDs in the checked-in December 2026 XML. All ten recoveries came from replaying preserved primary captures. None of the seven historical full-text claims for baseline gaps passed verification.

| Tier | Official IDs | Baseline full / metadata / failed | Candidate full / metadata / failed |
| --- | ---: | ---: | ---: |
| A | 36,781 | 32,706 / 4,075 / 0 | 32,716 / 4,065 / 0 |
| B | 126,857 | 83,676 / 43,181 / 0 | 83,676 / 43,181 / 0 |
| C | 17,722 | 12,305 / 5,417 / 0 | 12,305 / 5,417 / 0 |
| All | 181,360 | 128,687 / 52,673 / 0 | 128,697 / 52,663 / 0 |

| Artifact | SHA-256 |
| --- | --- |
| Frozen XML | `629718343b6ae7f13d4ae520b0798dde776b553e2f5186f9d08d9fbead61dedd` |
| Baseline JSONL | `4141571c3ab6f5c54d23606e19b9fbf013d92c34e8859c31c0048ccedb522c83` |
| Candidate JSONL | `da1e66be2b696a89cdac269d36a0610b47ecdfd488aed614b3f550666d21f1a1` |

## What the comparison measures

The two data directories contain 153 state JSONL paths with 22 distinct file digests. Every distinct edition contains all official IDs. The two acquisition ledgers share a digest and contain only pending rows. The unpublished parser cache contains 91,876 entries. The scan groups exact file replicas, compares editions by `id_norma`, and replays 6,171 distinct receipts for all 4,075 baseline Tier A gaps. Existing baseline full texts retain their prior classification. The capture checks below apply to proposed gains. [Per-edition counts and loss digests](recovery-572-editions.csv)

A gain requires an archived publisher catalog entry binding the ID to the exact URL, the SHA-256 of the decompressed body, a fresh parse against the frozen XML identity, and independent review of the complete operative text. The review pins the text hash and distinguishes the original law from later consolidated text. The seven original laws include ID 139690 with its entire printed lottery schedule. The three consolidations retain surviving provisions, including both replacement annexes for ID 198980. The current parser reports legal status `unknown` for those three IDs (27722, 59286 and 198980), where the older baseline used `in_force`. The standalone candidate includes the original inventory receipt as status evidence. The output directory retains exact prior JSONL lines, including historical attachment receipts. [Per-law identity and completeness reviews](recovery-572-reviewed.json)

The historical full-text labels for IDs 42897, 209286 and 210060 omitted required tables or annexes. Captures for IDs 201496 and 201498 print conflicting law numbers. IDs 186400 and 200104 print conflicting dates. ID 186400 has a publisher correction on the page, but the current parser rejects the conflicting heading. A separate parser-positive case, ID 16084, still refers to an unavailable Annex XX. A single gazette page, unreviewed OCR and enactment summaries followed by repeal notices received no credit.

## Reproduce locally

Run from the repository root with the existing archives and a new output path. For the recorded run, Python was 3.15.2, Poppler was 26.11.0, Pillow was 13.0.0 and pypdf was 7.2.0. The command uses the local uv cache.

```sh
data=/Users/arthrod/_data/librejustice
work=$(mktemp -d)
uv run --offline --with jsonschema --with pyyaml --with pillow --with pypdf \
  python -m overlay.ci.state_recovery \
  --state "$data/sp_estadual" --unified "$data/unified-updates" \
  --baseline "$data/unified-updates/snapshots/20261204T140218Z-db99040b0b9f/sp_estadual.jsonl" \
  --output "$work/candidate"
```

`report.json` records both reconciliations, changed fields, per-edition claims and losses, source digests, and the SHA-256 of every promoted line. `capture-audit.jsonl` records the outcome for each distinct receipt and identifies the contributing editions by zero-based index into the report. `replaced-baseline-rows.jsonl` contains the ten prior rows in original order. The audit compares baseline and candidate line by line and independently recounts both files. All 181,350 other lines, including every pre-existing full text, must match byte for byte.

## São Paulo Q2 follow-up for ALESP ID 37111

The [reviewed inline images](q2-37111-evidence.json) restore the two clauses and seven installments inside article 1 of Law 3,571/1956. The replay checks both the reviewed HTML and the earlier archived HTML for matching operative text and image order. The output retains the frozen catalogue's dates and status, and records the separate dates printed by the publisher. Release review remains pending.

```sh
data="$HOME/_data/librejustice"
uv run --offline --with jsonschema --with pyyaml python -m overlay.ci.q2_sp_inline \
  "$data/unified-updates/snapshots/20261204T140218Z-db99040b0b9f/sp_estadual.jsonl" \
  "$data/sp_estadual" "$data/verification/q2-sp-37111-replay"
```

The output contains the candidate JSONL, the original row and an audit of the frozen denominator and the single replacement.
