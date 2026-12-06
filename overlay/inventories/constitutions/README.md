# Frozen constitutional editions

Run these commands from the repository root.

```sh
python3 -m overlay.ingest.constitutions
python3 -m overlay.ingest.constitutions overlay/inventories/constitutions/BA/ec12/receipt.json
python3 -m unittest discover -s overlay/ingest/core/tests -p test_constitution_editions.py
```

The first command checks every retained edition and emits coverage for all 26 states and the Federal District. The second emits one edition with its verified artifact contents, publisher, jurisdiction, coverage limits and status. An empty edition list means the acquisition remains open. This pass prioritized the five Wave 1 states, DF and frozen São Paulo material. It also acquired CE, ES and SC. AC, AL, AM and RO active collectors were excluded from live acquisition. The other outstanding units have no independently verified edition in this pass.

Each edition has its own receipt and sibling artifact. For a new edition, retain the official source URL and original SHA-256, identify the publisher and edition from the body, and record the artifact filename, digest, representation, retained scope and specific coverage limits. Save historical editions in separate directories under the UF. Preserve amendment dates and an unknown cutoff separately when the text only establishes a lower bound.

PDF artifacts contain Poppler layout text, including page breaks, previous wording, notes and any unrelated gazette material. PDF layout can interleave columns. The DF artifact contains the law body, accompanied by the original HTML and amendment HTML. São Paulo artifacts contain the publisher's HTML with strikeouts. Coverage describes the evidence for permanent and transitional numbering separately. No edition has verified present-day force. São Paulo's 1967 revocation is supported by the frozen ALESP inventory.

To verify an original file, append `--source /path/to/file` to a single-edition command. Replay compares its SHA-256 and, for PDF layout text, reruns Poppler and compares the entire extracted byte stream. The original PDF downloads from this run are retained locally under `$(git rev-parse --git-common-dir)/constitution-sources/<source_sha256>`. The smaller derivatives and receipts are in Git. Baseline replay needs Python only. Exact PDF re-extraction was checked with Poppler 26.11.0.
