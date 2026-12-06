# Paraná and Rio de Janeiro

The normal overlay importer and search builder run at `6581b16042814aa9eeaac64034a64e0496ff974d`. This revision contains the catalog importer from `ed194ad`, the legal-reference collision handling from `86e0453`, and its reconciled manifest. The benchmark uses the checked-in parser, validation threshold, default checkpoint batch size and manifests.

| Measured input | Stored bytes | Scope |
|---|---:|---|
| PR annual ordinary-law archive | 1,242,075 | 58 annual listings from 1968–2026, excluding 2020. Earlier years and other types remain open. |
| PR annual receipt ledger | 35,732 | 17,725 annual observations, 17,724 distinct portal IDs. |
| PR full-text capture | 2,927 | Lei 22.058/2024. |
| RJ ALERJ full-text capture | 2,168 | Lei 10.387/2024, the act configured by the RJ import manifest. |
| RJ ALERJ 1975 capture directory | 11,591 | Two compressed act pages (10,576 bytes), two receipts and the directory index. |
| RJ ALERJ ordinary-law catalog pages | 226,125 | Sixteen compressed pages and their receipts. |
| RJ Casa Civil workbook | 1,811,462 | The two law sheets contain 11,041 identified row observations plus one nonempty row lacking an identifier. |

The PR store contains one full law and 17,722 metadata records. Publisher ID 258039 has conflicting identities in annual catalogs and remains in the failure report. The default RJ manifest emits one full law. Each source's independent overlay search snapshot includes one full document. Each file occupies 40,960 bytes with 16,384 bytes in FTS5 shadow tables. SQLite page minima affect these one-document indexes. Adding the two file sizes describes these two separate databases only.

The RJ register is a separate benchmark staging table keyed by sheet and row position. It retains the identifier and a JSON array of values from each identified row, including repeated or annotated identifiers. The publisher's checked-in audit counts 10,737 distinct integer numbers on the ordinary-law sheet and 220 on the complementary-law sheet. The other workbook tabs fall outside the two-sheet law-register audit. The register has no normalized legal identities or full-text search index. Its 4,603,904 bytes include the rows, a primary-key index and an identifier index. Rows 2, 3 and 10,430 of the ordinary-law sheet match the three ALERJ captures by law number (1, 2 and 10,387) and publication year (1975, 1975 and 2024). Their gazette publication dates are 1975-11-14, 1975-11-14 and 2024-05-24. Adding the workbook to the normalized corpus would count these overlapping observations again.

The RJ parser's normal archive-directory entry point separately imported the two 1975 acts through the shared runner with explicit raw input. Both passed validation and entered the search index. Their two-row corpus is 39,199 bytes and its independent SQLite file is 102,400 bytes with 36,864 bytes in FTS objects. [Historic act results](rj-1975.json).

A separate private store tested a nonzero historical backfill. It first imported and indexed the 2024 act, then replayed the 1975 capture directory against that store. Two additions grew the corpus by 39,199 bytes and the served index by 65,536 bytes. The importer took 0.338414 seconds (44,826,624 bytes peak RSS), followed by 0.232557 seconds to rebuild the search snapshot. A fresh second replay found two duplicates, zero additions, the same corpus digest, and zero index growth. This cross-sectional backfill measures captured inputs and gives no estimate of daily arrivals. [Backfill measurements](rj-backfill.json).

The offline ALERJ catalog scanner on revision `4d42f164a2d34cc9853eeebe4ea82cf2e2af0efc` verified the digest on each of 16 publisher page receipts. It reconciled 240 observations to 225 distinct IDs, including the two 1975 act IDs. The last page points to the next start offset of 225. The scanner measured an in-memory inventory replay, with no normalized corpus or search index generated. [Portal inventory results](rj-portal.json).

## Reproduce

From this repository, with the pinned commit object available locally, run:

```sh
umask 077
scratch=$(mktemp -d)
git clone --quiet --shared --no-checkout . "$scratch/importer"
git -C "$scratch/importer" checkout --quiet --detach 6581b16042814aa9eeaac64034a64e0496ff974d
uv run --no-project --with 'openpyxl==3.1.5' --with 'PyYAML==6.0.4' --with 'jsonschema==4.26.0' \
  python docs/benchmarks/wave1/pr-rj/measure.py "$scratch/importer" > "$scratch/result.json"
```

Add `--historic-only` to the measurement command for the two 1975 acts. Use `--backfill-only` for the nonzero, independently replayed historical backfill. For the 16-page inventory, check out `4d42f164a2d34cc9853eeebe4ea82cf2e2af0efc` in the private importer clone and use `--portal-only`.

The script creates a mode-0700 temporary directory for JSONL stores, search state and the workbook database. It removes that directory at exit. Each phase gets a fresh Python process. Elapsed time includes module loading, validation, reading and writing the store, and reading back sizes and checksums, from entry into the worker. Peak RSS is the OS process high-water mark. File sizes are logical bytes and SQLite object sizes are allocated pages from `dbstat`. The platform needs SQLite with FTS5 and dbstat, and macOS or Linux for RSS accounting. [measured.json](measured.json) includes the Python, SQLite and dependency versions.

Refresh reopens the private initial store and replays the same frozen inputs. PR and RJ compare normalized store SHA-256 and importer counters. The workbook reloads both law sheets and compares payloads by row location. This measures a complete re-read with zero observed additions or updates. A changed or reordered workbook would require reconciling row identities before treating its differences as changes to laws. Acquisition latency, historical change rates and publication cadence remain unmeasured.
