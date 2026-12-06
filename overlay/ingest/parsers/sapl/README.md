# Acre and Rondônia SAPL inventories

From the repository root, replay a frozen inventory without network access:

```sh
python -m overlay.ingest.parsers.sapl.inventory replay ac overlay/inventories/sapl/ac
```

Replace `ac` with `ro` for Rondônia. The report gives the publisher total, unique observed IDs, counts by year and tipo (including their intersection), SHA-256 of each uncompressed page, and missing pages. A partial replay exits 1. Publication remains pending for both waves.

For a new observation, use a new cache directory. With the overlay Python dependencies installed:

```sh
python -m overlay.ingest.parsers.sapl.inventory acquire ac /tmp/sapl-ac-new
python -m overlay.ingest.parsers.sapl.inventory freeze ac /tmp/sapl-ac-new /tmp/sapl-ac-frozen
python -m overlay.ingest.parsers.sapl.inventory diff ac overlay/inventories/sapl/ac /tmp/sapl-ac-frozen
```

Resume by repeating the acquisition command against the same directory. Use one writer per cache and one acquisition per host. The client verifies URL-bound receipts, applies robots delays and request rates, rejects redirects, and tries transient failures at most three times. An interrupted request leaves an acquisition report with the failing page. The final manifest binds inventory origin, totals and page hashes.

Freeze accepts numbered JSON files and the bulk collector's final manifest. The destination must be empty. An unfinished collection can be frozen as partial evidence. Probe fixtures are the original default-size responses, independent of the numbered bulk pages. The diff reports sorted IDs added, removed, or changed across the complete publisher rows. For partial inputs, it compares only the observed rows and exits 1.
