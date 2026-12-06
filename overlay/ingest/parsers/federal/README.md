# Federal Source Parser (`overlay.ingest.parsers.federal`)

Ingests Brazilian federal enacted legislation (`jurisdiction: br.federal`, `schema_version: "1.1.0"`) for Justiça Livre by combining the bulk `danalec/legalize-br` metadata archive with official full-text enrichment and pre-1988 gap-fill from Senado Dados Abertos (`legis.senado.leg.br`) and Câmara dos Deputados (`www2.camara.leg.br/legin`).

## Data Sources & Licensing

- **Bulk Index (`danalec/legalize-br`)**:
  - Archive: `https://codeload.github.com/danalec/legalize-br/tar.gz/refs/heads/main`
  - Licence: `BSD-3-Clause` (repository metadata/structure); underlying Brazilian statutory text is in the public domain under Lei nº 9.610/1998, Art. 8º, IV.
  - Scope caveats: Contains ementa-only Markdown records (`availability: "metadata_only"`, `consolidated: false`) spanning 1988–2026 across Federal, Estadual, Municipal, and bill (`PL`/`PLP`/`PEC`/`MPV`/`PLV`) entries, and omits pre-1988 federal codes (e.g., CLT 1943, Código Penal 1940, CPP 1941, CTN 1966).
- **Official Enrichment & Pre-1988 Gap-Fill**:
  - **Senado Federal Dados Abertos**: `https://legis.senado.leg.br/dadosabertos/legislacao/urn?urn=<urn>` + publication HTML (`https://legis.senado.leg.br/norma/<doc_id>/publicacao/<idBinario>`).
  - **Câmara dos Deputados (`legin`)**: `normaatualizada-pl.html` (consolidated) and `republicacao`/`norma-pl.html` (original/republished) HTML pages, including consolidated fallback for LGPD (`Lei 13.709/2018`) when Senado lacks `ATMV*` compilation.

## Filtering, Normalization & Amendment 1 Rules (`1.1.0`)

1. **Non-PL & Federal Filtering**:
   - Only `autoridade == "Federal"` records are emitted (quote-tolerant tarball pre-filter); `Estadual`, `Municipal`, `Distrital`, and missing-authority bill records are skipped.
   - Legislative bills (`rango` matching `PL`, `PLP`, `PEC`, `MPV`, `PDC`, `PLC`, `PDS`, `REQ`, `PLV`, hyphenated forms like `PL-1234`, multi-word forms like `Projeto de Lei` / `Proposta de Emenda à Constituição`, and `identificador` starting with `CAMARA-` unconditionally) emit zero documents.
2. **Canonical IDs & Article Extraction**:
   - Uses LexML URNs (`urn:lex:br:federal:<doc_type>:<yyyy-mm-dd>;<number>`) when present and valid against `overlay/contracts/interfaces.md`.
   - Extracts articles across Brazilian thousands separators (`Art. 1.000.` -> `"1000"`), ordinal-before-hyphen and double-hyphen suffixes (`Art. 3º-A` -> `"3-A"`, `Art. 359-M-A` -> `"359-M-A"`), missing `Art` dot (`Art 1.636.`), and articles lacking `º`/`.` before sentence start (`Art. 227 É dever...`, `Art. 169 Será...`) without false-splitting lowercase cross-references (`Art. 227 da Constituição`) or quoted amending paragraphs (`"Art. 15. ..."`).
   - Tracks structural `title_path` via rank-based stack popping (`PREÂMBULO` < `PARTE`/`LIVRO` < `TÍTULO` < `CAPÍTULO` < `SEÇÃO` < `SUBSEÇÃO` < `DISPOSIÇÕES`), preserving `PARTE > LIVRO` and `LIVRO > PARTE` orderings cleanly.
3. **`consolidated`, `availability`, `capture` & `versions[]` (No Fabrication)**:
   - `availability: "full_text"` on official parsed norms with extracted statutory body (`articles`); `availability: "metadata_only"` on ementa-only `legalize-br` records and XML-only records.
   - `capture`: `sha256` of exact raw input bytes, `media_type`, `role` (`act_record`, `consolidated_text`, `original_text`), and `retrieved_at` (honoring `JL_FIXED_NOW`).
   - `publication_date`: extracted from Senado `PUB` `<data>` or Câmara DOU publication lines when present.
   - `consolidated: true` ONLY when consolidated full text (`ATMVACD`, `ATMVA`, or Câmara `normaatualizada`) is parsed with real statutory body text.
   - **LGPD Commencement (`AC-3.4`)**: Explicit deferred commencement clauses (e.g., `Art. 65, I-A` added by `Lei 14.010/2020`) populate `versions[]` (`not_yet_in_force` until `2021-07-31`, `in_force` from `2021-08-01`, `evidence: "commencement_clause"`, `history: "verified"`) ONLY on the explicitly referenced articles (`52`, `53`, `54`). All other articles and documents lacking explicit commencement evidence carry `history: "unavailable"` (and dated lookups return `status: "unknown"`).

## Caching, Integrity & Entry Points

- Downloaded tarballs (`legalize-br-<sha256[:12]>.tar.gz`) and official XML/HTML responses are cached under `${JL_CACHE_DIR:-/tmp/jl_cache}/federal` (never inside the git repository).
- Incomplete HTTP reads (`http.client.IncompleteRead`), malformed XML/HTML, and truncated/corrupt tarballs are never cached and raise `IncompleteInventoryError` when inventory integrity fails.
- Exposed parser contract (`overlay/ingest/parsers/federal/__init__.py` & `parser.py`):
  - `parse(raw_input, manifest) -> Iterable[dict[str, Any]]`: handles local fixture paths (`.json`, `.md`, `.html`, `.tar.gz`), dicts/strings/bytes, and live tarball URLs with `core_set` official enrichment.
  - `parse_inventory(raw_input, manifest) -> InventoryResult`: returns `documents` and `failures` (`FailedRecord`) for three-bucket accounting (`inventory_count == full_text + metadata_only + failed`).
  - `count_inventory(raw_input, manifest) -> int | None` & `count_index(manifest) -> int | None`: exact non-PL Federal dataset counts.
  - `resolve_article_at(doc, article_num, as_of) -> dict[str, Any]`: resolves dated article text, status, history, and evidence at `as_of` (`YYYY-MM-DD`).

## Verify complete federal acquisition

Run `python -m overlay.ingest.core --source federal --store-dir /result` with
`JL_CACHE_DIR=/cache`. The federal manifest enables publisher lookup for every
archive entry. Records with an unresolved lookup retain their original metadata
and record the acquisition error. The federal report reports these separately.

With the original inventory snapshot, the acquired snapshot, and the populated
cache, rerun this reconciliation offline:

```sh
python -m overlay.ingest.parsers.federal.verify_acquisition \
  /baseline/federal.jsonl /result/federal.jsonl /cache/federal
```

The command checks every baseline ID and every acquired publication hash. Six
decrees in the December 2026 archive had a signature date that differed from
the Senate register. The acquired records carry the official URN and date,
the original `discovery.id` and capture, and the URL and SHA-256 of the
Senate number lookup that established the correction.

### Annex evidence

Run the following in the ingestion Docker image with Poppler and Portuguese
Tesseract. Each scan writes a new source store. Keep the shared archive on a
durable volume so retries can reuse the original bytes and verified transcriptions.

```sh
python -m overlay.ingest.parsers.federal.annexes /input /cache/federal /archive /initial
python -m overlay.ingest.parsers.federal.annex_sources /initial/reports/federal-annexes.jsonl /archive --retry --neighbour-store /input/federal.jsonl --publication-cache /cache/federal
python -m overlay.ingest.parsers.federal.presidency /initial/reports/federal-annexes.jsonl /archive --retry
python -m overlay.ingest.parsers.federal.presidency_text /archive --workers 2 --retry
python -m overlay.ingest.parsers.federal.collection /initial /archive
python -m overlay.ingest.parsers.federal.annexes /input /cache/federal /archive /result
python -m overlay.ingest.parsers.federal.verify_annexes /baseline/federal.jsonl /result /archive /cache/federal
```

Each receipt carries the parent publication digest, captured attachments and
any gaps. The separate 1988 collection index gives the printed heading, PDF
page range, verbatim Gazette pointer and captured section text where an exact
dated heading can be identified. Duplicate sections include rectifications.
A Gazette citation can locate a missing annex while the annex remains unresolved.
Unreviewed whole-page OCR stays in evidence because scanned issues can contain
neighbouring acts. The CPP forms have separately reviewed transcripts pinned
to both Senate images and the two-page Câmara PDF.

The Presidency collector verifies the date, number or appropriation amount on
the archived government landing page before following its PDF links. The
Internet Archive CDX records preserve the government URL, capture time, MIME
type and original SHA-1. The local archive also stores SHA-256 hashes for the
catalogue, HTML, PDF and OCR. Reviewed passages identify individual annex pages
and preserve a separately published correction as a separate source. The
snapshot reports how many archived PDFs have OCR and how many unresolved acts
already have a Presidency facsimile.

### Senate annual inventory (Plan 2)

To freeze official annual lists and each listed act's publication and amendment references, run from the repository root:

```sh
python -m overlay.ingest.parsers.federal.senate_inventory /data/senate/run-1 --start 1889 --end 2026 --contact "$JL_PUBLISHER_CONTACT"
```

Supply the project's monitored contact email for collection. The client checks the publisher's robots rules, spaces requests at least one second apart, and stops on denial or an HTTP failure. Repeat the command with the same directory to resume. A completed generation replays without network access and verifies original response hashes, output bytes and counts. Offline replay also works by omitting `--contact`.

A fresh collection uses a new directory. Supply `--previous /data/senate/run-1` with the same year range for a JSONL diff of added, removed, changed and recaptured act IDs. The manifest `inventory.json` appears after every requested year and its details succeed. Annual totals count distinct Senate IDs. The raw count and duplicate ID counts are retained alongside type and tier totals. Evidence for each annual response and act detail is retained under `captures/` and `blobs/`.

Nine annual list responses from the December 2026 survey are archived in [the Senate sample](../../../inventories/federal/senate/summary.json). They contain 15,123 publisher rows for 15,076 distinct Senate IDs. The years are 1891, 1920, 1946, 1970, 1990, 2005, 2015, 2020 and 2025. Each ZIP member contains the original response bytes. The summary includes hashes, request URLs, the publisher's version string and per-year duplicate IDs. These are annual list counts. Complete detail retrieval and enumeration of the other years remain open.

Use `--annual-sample` to reuse these historical annual lists during a freeze. Other missing captures, including each act’s detail, still require either the matching local receipt or identified network collection. Omit the flag to collect new lists.

### Federal publication completeness (F4)

The former act-ID branches selected the Câmara updated edition for Lei 13.709/2018
and selected reviewed Gazette regions for 24 URNs. The Câmara lookup now obtains
identity from the official heading in a digest-verified consolidated capture
in `overlay/fixtures/captures.yaml` and checks the retrieved edition again.
Reviewed regions bind to the exact parent publication SHA-256. Their Gazette
digests and page bounds still apply. The federal manifest's 12 core URNs select
records for acquisition and coverage accounting. All records use the same body
parser and availability rules.

The [independent F4 audit for issue 673](../../../inventories/federal/pilot/f4/README.md) compares the frozen and corrected candidates with the archived publications and records missing evidence per act.

The earlier offline sample below used the first 400 distinct URNs ordered by SHA-256 of the
UTF-8 URN in the 790-record local acquisition store. Reproduce from the root:

```sh
python -m overlay.ingest.parsers.federal.verify_publication_sample \
  /tmp/jl-federal-alltext/upgrade/federal.jsonl /tmp/jl_cache/federal
```

All 400 source digests matched. The sample included 357 decrees, 23 decree-laws,
17 laws, two legislative decrees and the Constitution. Seven captures contained
HTML tables, 90 mentioned an annex and 320 contained parentheses. For the 330
counted as full text, the extracted character sequence matched the visible
publication after whitespace normalization and removal of struck and non-body
markup. The Câmara comparison begins at the first article.

The other 70 retain available passages in the metadata-only bucket.
Overlapping reasons were publisher placeholders (64), empty final headings
(47), references to missing annexes after signature (16), and unverified
attachments (2). The replay checks the archived HTML. It cannot detect pages
silently omitted by the publisher without a surviving reference, verify the
reading order of complex visual tables, or establish the contents of an
untranscribed image. Câmara fallback discovery covers catalogued editions.
### F2 sampled inventory cross-check (#487)

Run `python -m overlay.ingest.parsers.federal.legin_crosscheck` offline. The
Câmara archive preserves the complete first (and only) result page of each
selected federal year/type query, with URLs and hashes in
`overlay/inventories/federal/camara/sources.json`. The comparison reads the
separate frozen Senate annual responses. The common identity is act type,
signature date and number including any letter suffix (e.g. Lei 14-A/1891).
Repeated identities count once. The discrepancy rate is the count of IDs found
on just one side divided by the count found on either side, per year and type.
Above 1%, the two directional ID lists are open questions until investigated.

| Year | Selected type | Matched / distinct union |
|---|---|---|
| 1891 | Numbered ordinary law | 8/8 |
| 1920 | Numbered ordinary law | 4/4 |
| 1946 | Numbered ordinary law | 12/12 |
| 1970 | Complementary law | 5/5 |
| 1988 | Complementary law | Unmeasured (2 Câmara IDs) |
| 1990 | Complementary law | 2/2 |
| 2005 | Complementary law | 3/3 |
| 2015 | Complementary law | 5/5 |
| 2020 | Complementary law | 5/5 |
| 2025 | Complementary law | 13/13 |

These single-type strata keep acquisition to one result page per year.
The nine comparisons cover 57 distinct IDs. All nine rates are 0%.
All-type annual reconciliation and the tenth paired year remain open. The
1988 Senate annual response is missing from the freeze. The prior Senate robots
403 precludes fetching it in this run. A secondary archive or two individually
located laws cannot establish the missing annual enumeration.

### Offline Senate acquisition (F3, F6, F7)

Run from the checkout root with the overlay Python dependencies installed.

```sh
python -m overlay.ingest.parsers.federal.senate_acquisition /tmp/senate-acquisition
cmp /tmp/senate-acquisition/summary.json overlay/inventories/federal/senate/acquisition-summary.json
```

The default denominator is the nine frozen F1 annual lists. Supply
`--generation DIR` for a completed F1 detail freeze and repeat `--cache DIR` for
additional official publication and URN captures in the existing collector's
filename format. The command works entirely offline. The prior identified
collector received HTTP 403 at the Senate robots endpoint.

The ledger contains one row per Senate ID. Each acquired version has a role,
publisher URL, raw SHA-256, text and parsed articles. The bundled captures
include the three matching Senate URN responses and their Câmara compilations
distributed by the Senate. The CDC also has a Câmara original linked from its
official landing page in the federal sample fixture. No matching Senate original
was available. The complete sequence of base article numbers was checked for
each of these four bodies. Scan references remain metadata. Missing local detail
is an acquisition gap and provides no evidence about what the publisher holds.
The ledger preserves publication references and vides where captured for the
separate status and refresh work.

| Frozen tier | Full text | Metadata only | Failed |
| --- | ---: | ---: | ---: |
| A | 3 | 2,898 | 0 |
| B | 0 | 8,244 | 0 |
| C | 0 | 3,931 | 0 |

All 15,076 distinct IDs reconcile. The 99% A and 98% B text targets remain
open. The other years since 1889 and their nationwide denominator remain unknown.

### Câmara publication acquisition for the F2 matches (F3, #641)

On 6 December 2026, all 57 frozen pairs had a linked original publication and
15 also had a LegIn updated HTML edition. All 57 acts were Tier A and previously
metadata only. The gate accepted **52 original editions and 10 updated editions**.
The updated editions add a version of an already counted act. The other 42
detail pages offered no qualifying updated edition in this freeze.

| Population | Full text | Metadata only | Failed | Full-text gain |
| --- | ---: | ---: | ---: | ---: |
| F2 matched acts | 52 | 5 | 0 | +52 |
| Frozen Tier A | 55 | 2,846 | 0 | +52 |
| Frozen Tier B | 0 | 8,244 | 0 | 0 |
| Frozen Tier C | 0 | 3,931 | 0 | 0 |
| All nine frozen Senate years | 55 | 15,021 | 0 | +52 |

Five acts have an incomplete original. Lei 3.991/1920 has an unresolved article
boundary and an unreviewed 14-page credit schedule. Lei 4.050/1920 refers to
tables A–E absent from the publication. Lei 4.230/1920 prints two distinct
articles numbered 60. Lei 3/1946 summarizes appropriations and refers to
missing schedules 1–22. LC 214/2025 has unresolved article numbering and annex
material. Its separate republication annex is captured under its own URL.
The five incomplete updated editions are LC 8, 151, 175, 176 and 214.
The replay ledger preserves the publisher text and the individual reasons.

The edition check binds the Senate ID and the Câmara record to the frozen
year/type results, verifies the publisher edition label and statutory identity,
and runs the federal article, visible-text and attachment checks. Reviewed
annex tables for LC 173 and LC 176 are pinned to the exact edition and PDF
hashes. LC 173's compiled HTML also matches the reviewed table cell by cell.
LC 176's compiled annex differs from the reviewed PDF and remains incomplete.

**Offline reproduction.** From the checkout root with the overlay Python
dependencies installed, run:

```sh
python -m overlay.ingest.parsers.federal.camara_acquisition /tmp/camara-f3
cmp /tmp/camara-f3/summary.json overlay/inventories/federal/camara/publication-summary.json
```

The summary pins the generated ledger SHA-256, gives the three buckets by
year and tier, and lists Senate IDs missing each complete edition role.
The 57-row ledger includes complete versions, incomplete editions, annex
receipts and errors. The scanner also verifies the prior 15,076-row ledger
digest before computing the change in coverage. The 1988 Câmara results have
no matching frozen Senate year.

The [capture archive](../../../inventories/federal/camara/publication-captures.zip)
contains 136 URL receipts and their SHA-256-addressed response bodies: 57
catalogues, 72 editions, five annex PDFs and two policy responses. Source:
Câmara dos Deputados, LegIn; the attached gazette pages identify their issuing
authorities. The archive is 3,968,562 bytes, SHA-256
`43a5f74ee38da2a7f2c4a59c99a6cce57e0379727bffb43317909db66f98b323`.

For a new acquisition use `--live --source CACHE_DIRECTORY` with a fresh
directory. The scanner uses only the HTTPS LegIn origin, checks the reviewed
robots and terms, declines redirects, identifies itself as JusticaLivre with
the project URL, and waits at least two seconds after each request. The live
cache supports resuming an interrupted run. During discovery one link in
LC 214 led to a different Câmara act, LC 227/2026. Its response is excluded
from the freeze and the scanner now rejects that cross-act attachment binding.

## Federal act status and history (F5)

The normalized schema spells the plan's `not_verified` value `unknown`. A Senate detail contributes its incoming `vides` to `act_history` in publisher order, including the later act, edition, publication particulars and affected provisions. `status_evidence` identifies the Senate XML by URL and SHA-256, lists the publication records and gives zero-based indexes into that history. The separate document capture identifies the selected text. Discovery-only records retain the supplier's claim in `discovery_status`.

A linked, permanent whole-act repeal or revival can establish status. Competing whole-act declarations are ordered by publication date. Incompatible declarations on the same date or competing declarations without dates leave status unknown. A publication date orders declarations only. The commencement field still requires a separate statutory clause. Original text, compilations and partial republications alone cannot establish present force.

An offline check of 790 distinct Senate details and their paired text captures found 2,405 incoming links. An independent tally of publisher labels and publication order matched 588 revoked, 201 unknown and one explicitly revived act. These are pilot counts. The full Tier A census and the lawyer sample remain pending.

| Act | Senate detail capture SHA-256 | Publisher evidence |
| --- | --- | --- |
| Decreto 96.007/1988, Senate 518647 | `e0a4861ce4cb325f006369b249becee8e132333e741b772917a0c6089f727f14` | Permanent whole-act repeal, later act 570701, edition 13836914, published 13 May 1991 |
| Decreto 95.728/1988, Senate 518368 | `855740db51f7739b2eace318159d199f399ac3390be7e96b25f4e2d7a4ecf9e5` | Permanent repeal published 21 September 1994, followed by permanent revival published 5 November 1997 |

Run `python -m overlay.ingest.parsers.federal.senate_inventory FROZEN_DIRECTORY --tier-a-status` to emit one JSONL row per Tier A act in a completed F1 generation. Replay checks the frozen manifest, annual list, detail receipt, original XML digest and act identity. Its output uses the plan vocabulary, including `not_verified`. The detail's publisher update date bounds the evidence in this offline report.

## Revalidation of the originating federal pilot (F3)

The [per-ID ledger and reproduction instructions](../../../inventories/federal/pilot/README.md) compare all 790 baseline records against isolated, archive-only replays of their primary editions. The report includes the historical acquisition window, original and compiled edition evidence, article changes by tier, and reasons for withholding full-text credit.
