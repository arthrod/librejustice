# São Paulo estadual and federal pilot

The two independent, frozen unified snapshots are from 4 December 2026. The
later generation is the normalized input used in the X7 baseline in commit
`33c36fcf5926`. The measurement ran the overlay publisher from
`469032527378` with its normal JSON Schema validator on both complete JSONL
files in each generation. A private directory links only those two source
files. All database and staging writes occur below a new temporary directory.
Both phases use the same input directory and private state, with a fresh
publisher process for each phase. No database service is required.

From the repository root, set `snapshots` to the local frozen snapshot parent
and run the following commands. The SQLite build needs FTS5 and dbstat.

```sh
tool=docs/benchmarks/wave1/sp-federal
older="$snapshots/20261204T124042Z-13d77e6796a2"
newer="$snapshots/20261204T140218Z-db99040b0b9f"
PYTHONPATH=. uv run --no-project --python 3.13 --with jsonschema==4.26.0 --with pyyaml==6.0.4 \
  python "$tool/measure.py" "$older" "$newer"
PYTHONPATH=. uv run --no-project --python 3.13 --with jsonschema==4.26.0 --with pyyaml==6.0.4 \
  python "$tool/senate.py" "$newer/federal.jsonl"
```

[measurement.json](measurement.json) records wall time inside the real
`snapshot()` call, publisher-process peak resident bytes, the final database
file, SQLite object allocation from `dbstat`, full document and FTS row
counts, SHA-256s and serialized bytes by availability. The snapshot filters
metadata-only documents from its searchable database. Their descriptions
can still occupy bytes in the JSONL `text` field. `fts_bytes` sums the FTS5
shadow objects and is included in the file total. `observed_peak_state_file_bytes`
sums apparent sizes of files under the private state directory sampled at
200 ms; transient higher peaks can be missed. It excludes input files, unrelated
application data and scratch outside the state directory. The refresh measures
a complete atomic SQLite replacement after actual publisher inputs changed.
Input scans, hashing, independent measurement queries, upstream acquisition
and native PostgreSQL loading are outside the publisher timer. No OS cache
flush was performed. The run shared host CPU and disk with other activity.

[senate.json](senate.json) records a separate offline acquisition replay against
nine captured official annual lists. The normal importer reproduced the
checked-in acquisition summary byte for byte. The 15,123 annual list rows
resolve to 15,076 Senate IDs. Only three had acquired full text, and the other
15,073 remained metadata-only. All three full laws occur in the X7 federal
pilot; the other 787 X7 pilot acts are dated outside these nine years. Keep
the Senate acquisition ledger and the federal pilot search database as
separate measurements. The federal pilot's availability labels describe its
frozen edition and can change under a subsequent parser or evidence review.

## Combined Wave 1 search build

[combined.json](combined.json) measures a separate initial publication of all
seven normalized source files into one empty private SQLite database. It
uses the same publisher, timing boundary, RSS and storage accounting as the
two-generation run. The five state files include the three ALERJ laws, the
Paraná reconciled catalog and the three regional sample acts. This timed
stage begins after the state importers produced their normalized files.
The RJ workbook and the Senate acquisition ledger have their own formats
and separate staging measurements.

To recreate the five normalized state files from the repo root, prepare the
pinned private importer checkout using the [PR/RJ instructions](../pr-rj/README.md).
Set `importer` to its absolute path and run:

```sh
umask 077
states=$(mktemp -d)
for source in ba_estadual mg_estadual rs_estadual; do
  PYTHONPATH=. uv run --no-project --python 3.13 --with jsonschema==4.26.0 --with pyyaml==6.0.4 \
    python -m overlay.ingest.core --source "$source" --store-dir "$states"
done
(
  cd "$importer" || exit 1
  for source in pr_estadual rj_estadual; do
    PYTHONPATH=. uv run --no-project --python 3.13 --with jsonschema==4.26.0 --with pyyaml==6.0.4 \
      python -m overlay.ingest.core --source "$source" --store-dir "$states"
  done
  PYTHONPATH=. uv run --no-project --python 3.13 --with jsonschema==4.26.0 --with pyyaml==6.0.4 \
    python -m overlay.ingest.core --source rj_estadual --store-dir "$states" \
    --raw-input "$importer/overlay/fixtures/raw/rj_estadual/1975"
)
PYTHONPATH=. uv run --no-project --python 3.13 --with jsonschema==4.26.0 --with pyyaml==6.0.4 \
  python "$tool/combined.py" "$newer" "$states"
```

The recorded combined build overlapped the latter part of the two-source
refresh on this shared host. Each used its own private state and database.

[repeat.json](repeat.json) records a second execution of the two-generation
command in a new private directory. Both executions matched on the two source
digests per generation, changes by source, indexed row counts, final file
sizes and every named SQLite object's page allocation.
