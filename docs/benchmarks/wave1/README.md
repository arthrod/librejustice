# X7 · Federal and Wave 1 import capacity

The combined overlay import read **199,879 normalized records** across seven
sources, indexed **129,484 full texts** and published the search database in
**70.59 seconds**, with **488,587,264 bytes peak publisher RSS**. The
1,245,847,552-byte database includes 196,710,400 bytes of FTS5 structures.
[Combined build evidence](sp-federal/combined.json)

Issue #609 measures the files available on 6 December 2026. The full-size
search build uses the two federal and São Paulo JSONL files identified in the
[original X7 baseline](../../overlay/full-corpus-acceptance.md#x7-capacity-baseline-before-wave-1).
The five other states have different levels of evidence. A publisher register
row, a normalized record and a searchable full-text document have separate
denominators.

## Frozen input and normalized storage

| Import scope | Full-text rows | Metadata-only rows | Normalized JSONL bytes |
|---|---:|---:|---:|
| Federal, published 790-act X7 pilot generation | 790 | 0 | 17,351,573 |
| SP, X7 generation matched to the ALESP XML inventory | 128,687 | 52,673 | 1,011,872,321 |
| PR, 58 annual ordinary-law catalogs plus one captured text | 1 | 17,722 | 17,029,688 |
| RJ, full act in the ALERJ manifest | 1 | 0 | 2,478 |
| RJ, two separately captured 1975 ordinary laws | 2 | 0 | 39,199 |
| BA, MG and RS, one full act per source manifest | 3 | 0 | 25,408 |
| **Measured normalized files** | **129,484** | **70,395** | **1,046,320,667** |

These are the availability flags in the measured generations. The total sums
file lengths and rows across sources. The remainder of the report identifies
the files loaded together for each timing.

* **Federal.** The separate Senate acquisition ledger covers nine frozen annual
  lists. Its 15,123 observations resolve to 15,076 IDs, with 3 full texts and
  15,073 metadata-only rows. The ledger is 8,227,345 bytes. Its three full acts
  also appear in the pilot. Federal inventory coverage beyond those inputs is
  open. Offline replay took 1.857 s with 88,702,976 bytes peak RSS. [Senate acquisition measurement](sp-federal/senate.json)
* **SP.** All 181,360 inventory IDs are accounted for. Of those, 52,673 still
  lack a verified body in this generation. The stage includes all three ALESP
  inventory tiers. [Tier reconciliation](../../../overlay/inventories/sp_estadual/coverage-4141571c.json)
* **PR.** The normal reconciled importer read 17,725 observations representing
  17,724 portal IDs. It wrote 17,723 records and reported a conflicting published
  identity for ID 258039. The listings cover 1968–2026 with 2020 missing, and
  ordinary laws only. [Importer revision, hashes and evidence](pr-rj/README.md)
* **RJ.** The official Casa Civil workbook contains 10,819 identified ordinary-law
  rows and 222 complementary-law rows. One further populated row lacks an
  identifier. The staging import preserves repeated and annotated identifiers.
  It occupies 4,603,904 SQLite bytes for the two sheets, including its lookup
  indexes. The workbook occupies 1,811,462 bytes. The three captured RJ laws
  also occur in the workbook by number and year.
  A separate 16-page ALERJ catalog replay yielded 225 distinct portal IDs and
  a continuation cursor. Both 1975 IDs occur in those pages. The normalized
  total counts just the three captured acts. [Workbook measurement](pr-rj/measured.json) · [ALERJ catalog replay](pr-rj/rj-portal.json)
* **BA, MG and RS.** The inputs are one SEDUR HTML law, one SEF tax law and
  one law on page 5 of an official gazette. The three pinned files occupy
  1,077,671 bytes. MG's separate 2024 tax list has nine entries. Only the act
  with a verified body enters this measurement. [Sample files and results](samples/README.md)

## Source processing

Elapsed seconds include the work described by each harness. RSS is a process
high-water mark. Timing was serial within each harness on a shared host with
uncontrolled cache state. Compare phases within the same harness.

| Phase | Initial seconds | Unchanged replay seconds | Initial peak RSS, bytes |
|---|---:|---:|---:|
| PR normal importer | 8.847 | 7.874 | 193,658,880 |
| RJ normal single-act importer | 0.356 | 0.569 | 44,793,856 |
| RJ normal historical-act importer | 1.124 | 0.389 | 42,221,568 |
| RJ workbook read and SQLite staging | 2.210 | 1.609 | 55,771,136 |
| BA normal importer | 0.711 | 0.851 | 42,172,416 |
| MG normal importer | 0.866 | 0.735 | 42,008,576 |
| RS normal importer | 3.008 | 1.730 | 45,891,584 |

The earlier X7 reader spent 10.53 s scanning SP JSONL. The new combined
measurement includes validation, writing the document tables and building
FTS5. Acquisition and normalization precede that timer.

Each replay ran in a new process against its initial private store. PR, RJ,
BA, MG and RS retained identical normalized hashes. RJ workbook staging found
zero changed rows. The three BA/MG/RS acts together occupied 81,920 bytes
in the overlay search database, including 28,672 FTS5 bytes. The separate PR
and RJ indexes occupied 40,960 bytes each and contained one full document each.
These small databases include fixed SQLite page costs.

The two-act RJ backfill added 39,199 JSONL bytes in 0.338 s, followed by a
0.233 s SQLite rebuild that added 65,536 database bytes. Replaying the same
two captures in another process produced two duplicates and zero growth.
[Backfill evidence](pr-rj/rj-backfill.json)

## Historical refresh of the two large inputs

The 12:40 and 14:02 UTC snapshots from 4 December contain the same federal
and SP IDs. Comparing serialized records by source and ID found 26 SP
metadata-to-full promotions and four revised federal records. The publisher
validated the complete replacement files and rebuilt the search database
atomically. Searchable documents increased from 129,451 to 129,477.
The 70.59 s seven-source build above loaded the later inputs into an empty
database. The historical experiment measures replacement of a populated
two-source database. [Reproduction and input digests](sp-federal/README.md)

| Historical two-source phase | Trial 1 s | Independent trial 2 s | Peak RSS bytes, trials 1 / 2 | Final database bytes | FTS5 bytes |
|---|---:|---:|---:|---:|---:|
| Build older snapshot in empty state | 143.287 | 122.755 | 320,274,432 / 421,609,472 | 1,245,999,104 | 196,710,400 |
| Refresh with newer snapshot | 85.640 | 185.522 | 485,621,760 / 332,988,416 | 1,245,691,904 | 196,681,728 |

Both independent runs found the same 30 changed records and reproduced every
reported SQLite object allocation. During replacement, both sampled
2,491,700,736 bytes of private state files while the old database was still
available. Timing varied with host load and cache state. For a night with
these exact inputs, **1.4–3.1 minutes** was spent on the offline search
replacement alone. A production nightly budget also needs the acquisition and native
phases described below. [First run](sp-federal/measurement.json) · [Independent repeat](sp-federal/repeat.json)

## Native PostgreSQL import and repeat

Two fresh databases each started at 211,982,015 bytes after migrations. The
baseline handoff had 4,397,850 JSONL bytes. It loaded 69 full acts across all
seven sources and produced 2,705 native article/version rows. The second
handoff had 4,488,572 bytes and added eight actual federal and eight SP acts.
Both trials reached 85 acts and 2,788 article/version rows. A third process
replayed the identical handoff. Native sync checked exported article hashes
against the searchable index before marking additions applied.
[Native method, commands and image IDs](native/README.md)

| Native sync phase | Trial 1 s | Trial 2 s | Client peak RSS bytes, trials 1 / 2 | WAL bytes, trials 1 / 2 |
|---|---:|---:|---:|---:|
| Initial 69 acts | 14.165 | 21.149 | 60,686,336 / 58,589,184 | 35,050,416 / 46,373,400 |
| Add 16 acts | 2.063 | 1.494 | 57,413,632 / 57,081,856 | 1,686,176 / 904,488 |
| Unchanged, zero applied | 0.245 | 0.273 | 40,050,688 / 39,997,440 | 15,376 / 15,376 |

After the additions, the databases occupied 239,523,519 and 239,548,095 bytes.
The combined article and title BM25 indexes occupied 8,814,592 and 8,806,400
bytes respectively. The first trial's article table occupied 14,557,184 bytes
plus 8,372,224 bytes of attached indexes. PostgreSQL container memory peaked
at 730,812,416 and 757,153,792 bytes over the respective container lifetimes,
including initialization and cache. The largest separate client container
peak was 115,499,008 bytes. The 2 GiB limits applied separately. Production
query concurrency and whole-corpus native loading were outside these trials.
[Per-phase relation, index and memory measurements](native/results.json)

The prior native snapshot provides a larger physical comparison: 65,468 acts
and 410,549 article rows, with municipal rows predominating. Its five measured
legal relations used 1,117,184,000 table bytes and 749,199,360 attached index
bytes. The snapshot's whole database occupied 10,621,015,743 bytes including
unrelated decisions. Its population differs from both private databases and
the combined overlay index. [Original native measurements](../../overlay/full-corpus-acceptance.md#postgresql-allocation-and-read-costs)

## Capacity decision

* **Disk.** Keeping the seven-source JSONL and its current SQLite database
  needs 2,292,168,219 logical bytes. Allowing one old and one new database of
  the measured size alongside one input generation gives 3,538,015,771 bytes.
  Keeping two generations of both gives 4,584,336,438 bytes. Add raw capture
  retention, filesystem overhead, PostgreSQL, WAL, backups and free-space
  reserve when those components share a device. The measured historical
  rebuild separately recorded its transient old-plus-new SQLite footprint.
* **Growth to 27 units.** Keep the measured seven-source total as the base.
  For additional, disjoint SP-like inventory, the measured means imply about
  6,892 serialized bytes per new full record and 2,373 per metadata-only
  record. A conditional 10,000 further records would therefore add about
  23.7 MB of JSONL if all metadata, or 68.9 MB if all full. At the measured
  combined search mix, 10,000 more searchable full records would add about
  96.2 MB of SQLite, including 15.2 MB of FTS structures. Apply those rates
  only to additional inventories with comparable record lengths, schema and
  indexing. Existing-record promotions replace prior metadata bytes. The
  remaining 21 units and uncaptured portions of the six measured states lack
  the inventory counts, body mix and article lengths needed to turn this into
  a national disk or import-time estimate.
* **Hosting.** These offline workloads fit on the test machine. The largest
  observed memory figures apply to specific processes or containers. A host
  change for national deployment cannot be justified from these measurements.
  Nightly acquisition, PDF/OCR, native load across the full population,
  concurrent searches and production cutover still lack an end-to-end time
  and memory measurement. Keep the earlier X7 national scenarios conditional.

Run `python3 docs/benchmarks/wave1/verify.py` to reconcile the committed
evidence without the gigabyte-scale input files.
