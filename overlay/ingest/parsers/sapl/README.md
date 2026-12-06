# State assembly SAPL inventories

From the repository root, replay a frozen inventory without network access:

```sh
python -m overlay.ingest.parsers.sapl.inventory replay ac overlay/inventories/sapl/ac
```

The adapter accepts Acre (`ac`), Alagoas (`al`), Amazonas (`am`), and Rondônia (`ro`). The report gives the publisher total, unique observed IDs, counts by year and tipo (including their intersection), SHA-256 of each uncompressed page, and missing pages. A partial replay exits 1. All four reports also count rows by state publication tier. Tier A covers constitutions, constitutional amendments, ordinary laws, and complementary laws. Tier B covers numbered decrees and decree-laws. Remaining norms count toward tier C. The count describes inventory records, regardless of whether their full text has been acquired.

For a new observation, use a new cache directory. With the overlay Python dependencies installed:

```sh
python -m overlay.ingest.parsers.sapl.inventory acquire am /tmp/sapl-am-new
python -m overlay.ingest.parsers.sapl.inventory freeze am /tmp/sapl-am-new /tmp/sapl-am-frozen
python -m overlay.ingest.parsers.sapl.inventory diff am overlay/inventories/sapl/am /tmp/sapl-am-frozen
```

Resume by repeating the acquisition command against the same directory. Use one writer per cache and one acquisition per host. The client verifies URL-bound receipts, applies robots delays and request rates, rejects redirects, and identifies the project in its User-Agent. HTTP denials, including 429, stop the acquisition. Selected transient transport and server errors allow at most three attempts. An interrupted request leaves an acquisition report with the failing page. The final manifest binds inventory origin, totals and page hashes.

Freeze accepts numbered JSON files and the bulk collector's final manifest. The destination must be empty. An unfinished collection can be frozen as partial evidence. Probe fixtures are the original default-size responses, independent of the numbered bulk pages. The diff reports sorted IDs added, removed, or changed across the complete publisher rows. For partial inputs, it compares only the observed rows and exits 1.

The Acre freeze reconciles all 3,736 published catalogue IDs across 38 pages. Tier A has 2,366 rows, tier B has zero and tier C has 1,370. The catalogue includes 380 Diário Oficial records and a Projeto de Lei among its remaining types. These publisher rows are retained in the denominator. Counts measure the catalogue, independently of full text and publication approval.

## Normalized Acre and Rondônia records

Run from the repository root with a state directory containing numbered collector pages or their frozen gzip equivalents. Omitting `--raw-input` uses the checked-in inventory. Both paths work offline.

```sh
python -m overlay.ingest.core --source ac_estadual --raw-input /tmp/lj-plan2-sapl-bulk/ac --store-dir /tmp/sapl-store
python -m overlay.ingest.core --source ro_estadual --raw-input /tmp/lj-plan2-sapl-bulk/ro --store-dir /tmp/sapl-store
```

A successful partial run writes `partial/<source_id>.jsonl` and its report under `partial/reports/`. A verified final manifest and complete page sequence publish directly under the store directory. The JSON report distinguishes these cases even when every numbered page arrived before the final manifest. Both successful cases exit zero. Use `--resume` after interrupting a run on the same snapshot. When the page set changes, rerun without that flag.

`index_count` is the publisher's total. `inventory.unique_ids` counts verified rows on observed pages, including bills listed in `inventory.excluded`. The eligible observed rows form the denominator for `full_text`, `metadata_only` and `failed`. Each normalized row retains the publisher fields, record URL, inventory page URL and uncompressed page digest. The SAPL ID remains stable when the publisher corrects an act's year or date.

Acre act 2508 has a reviewed one-page transcription tied to the official PDF's SHA-256. For Rondônia SAPL ID 12085 (Lei Complementar 1.233/2024), the parser replays the local DOE 100 PDF with Poppler’s `pdftotext` and checks the inventory row against the pinned SAPL specimen. Page 1 contains the three articles and signing protocol 0049364449. Article 3 establishes commencement on publication, 4 June 2024. Current legal status and subsequent article history remain unknown. Other Rondônia records, including unreviewed annex references, stay metadata only.

### Offline replay on 2026-12-06

| Capture | Verified pages | Observed IDs / publisher total | Full text | Metadata only | Excluded bills | Failed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Acre, final manifest | 38 / 38 | 3,736 / 3,736 | 3 | 3,732 | 1 | 0 |
| Rondônia, complete | 126 / 126 | 12,506 / 12,506 | 1 | 12,505 | 0 | 0 |

The Acre exclusion was SAPL ID 3772 on page 3. The complete Rondônia freeze contains all 126 numbered pages. Its 12,506 distinct publisher IDs yield one verified full text and 12,505 metadata-only records with no exclusions or failures. Page 24 matches the separately frozen SAPL specimen. The complete inventory establishes catalogue coverage only. The individual gazette remains the source of the three verified articles.

## Acre Tier A capture (issue 645)

The dedicated local generation is `/Users/arthrod/_data/librejustice/ac-tier-a/issue-645-v1`. Run these commands from the repository root with the overlay Python dependencies installed. Offline classification uses macOS textutil and Poppler's pdftotext, pdfimages and pdfdetach.

```sh
gen=/Users/arthrod/_data/librejustice/ac-tier-a/issue-645-v1
python -m overlay.ingest.parsers.sapl.ac_queue "$gen"
python -m overlay.ingest.parsers.sapl.acquire_ac --root "$gen" --policy-only
```

The first command reproduces the checked-in Q2 sample, complete queue and page bindings. The second checks current robots and the homepage for published terms. Inspect `policy/current.json`, the saved HTML and any linked terms. Record the reviewed fingerprint with `--approve-policy SHA256`. The observed homepage linked to CC BY 4.0 and displayed “Atribuir Fonte - Compartilhar Igual”. The discrepancy is preserved in the policy evidence. This run is for local acquisition.

```sh
python -u -m overlay.ingest.parsers.sapl.acquire_ac --root "$gen" --limit 2366
```

To continue a stopped batch, repeat the same command against the same generation. The worker verifies the original draw, receipts and source blobs, then starts at the first outstanding ID. `--limit` caps additional inventory rows. All generations of this worker share the lock, persistent clock and publisher stop record in `ac-tier-a/host`. A stopped policy check requires inspection. After an interrupted request without a verifiable committed response, inspect the in-flight record and request log before deciding whether another GET is justified. Keep a publisher denial in place.

For an offline snapshot, run `python -m overlay.ingest.parsers.sapl.ac_progress "$gen"`. To checkpoint a running worker, run `python -m overlay.ingest.parsers.sapl.ac_watch "$gen" --pid WORKER_PID`. The observer records snapshots on startup, after the Q2 sample, every 100 receipts and when the worker exits. `requests.jsonl` records source request start and finish times. The initial policy observations for this generation also have timestamps in `bootstrap/{robots,home}.json`.

`results.jsonl` covers all 2,366 IDs. Each verified text includes source identity evidence and a URL-bound receipt. A captured scan or an unresolved attachment can still count as metadata only. The acquisition status distinguishes pending rows from retrieved files. The 11 rows without a frozen original link remain eligible for Q2. The previously reviewed Portaria 55/2006 is outside Tier A.

For this generation the local launcher is `$gen/run.sh`. It uses the generation's private Python environment, starts one bounded worker, waits for its offline observer, and audits request spacing and order at exit. Start or restart it in a detached terminal with `tmux new-session -d -s librejustice-645 "$gen/run.sh"`. The worker's host lock also covers manual restarts. To audit while it runs, use `"$gen/venv/bin/python" -m overlay.ingest.parsers.sapl.ac_audit "$gen"`. Timestamped offline checkpoints and URL-bound receipts remain available after the terminal exits.

### Acre candidate import from a local acquisition

To run the normal importer against a captured generation, put the frozen Acre
inventory and an `acquisition` directory together. The acquisition directory
contains the queue, draw, receipts, responses and blobs produced by the
acquisition tools. Symlinks can also bind a local candidate to these inputs.

```sh
uv run --with pyyaml --with jsonschema python -m overlay.ingest.core \
  --source ac_estadual --raw-input /path/to/acre-inventory-with-acquisition \
  --store-dir /path/to/candidate
```

The importer checks the queue and inventory binding and verifies original bytes
against their response and receipt before classification. It replays the
acquisition read-only. Partial captures enrich available acts as the download
progresses. DOC and RTF replay currently uses macOS `textutil`, and PDF replay
uses Poppler. Candidate generation does not change the source release gate.
