# State assembly SAPL inventories

From the repository root, replay a frozen inventory without network access:

```sh
python -m overlay.ingest.parsers.sapl.inventory replay ac overlay/inventories/sapl/ac
```

The adapter accepts Acre (`ac`), Alagoas (`al`), Amazonas (`am`), and Rondônia (`ro`). The report gives the publisher total, unique observed IDs, counts by year and tipo (including their intersection), SHA-256 of each uncompressed page, and missing pages. A partial replay exits 1. The AC, AM and AL reports also count rows by state publication tier. Tier A covers constitutions, constitutional amendments, ordinary laws, and complementary laws. Tier B covers numbered decrees and decree-laws. Remaining norms count toward tier C. The count describes inventory records, regardless of whether their full text has been acquired.

For a new observation, use a new cache directory. With the overlay Python dependencies installed:

```sh
python -m overlay.ingest.parsers.sapl.inventory acquire am /tmp/sapl-am-new
python -m overlay.ingest.parsers.sapl.inventory freeze am /tmp/sapl-am-new /tmp/sapl-am-frozen
python -m overlay.ingest.parsers.sapl.inventory diff am overlay/inventories/sapl/am /tmp/sapl-am-frozen
```

Resume by repeating the acquisition command against the same directory. Use one writer per cache and one acquisition per host. The client verifies URL-bound receipts, applies robots delays and request rates, rejects redirects, and identifies the project in its User-Agent. HTTP denials, including 429, stop the acquisition. Selected transient transport and server errors allow at most three attempts. An interrupted request leaves an acquisition report with the failing page. The final manifest binds inventory origin, totals and page hashes.

Freeze accepts numbered JSON files and the bulk collector's final manifest. The destination must be empty. An unfinished collection can be frozen as partial evidence. Probe fixtures are the original default-size responses, independent of the numbered bulk pages. The diff reports sorted IDs added, removed, or changed across the complete publisher rows. For partial inputs, it compares only the observed rows and exits 1.

The Acre freeze reconciles all 3,736 published catalogue IDs across 38 pages. Tier A has 2,366 rows, tier B has zero and tier C has 1,370. The catalogue includes 380 Diário Oficial records and a Projeto de Lei among its remaining types. These publisher rows are retained in the denominator. Counts measure the catalogue, independently of full text and publication approval.
