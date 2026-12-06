# Native PostgreSQL refresh

Run from the repository root with the later X7 snapshot, the two local images
listed in [results.json](results.json), Docker, Poppler and uv. The host's uv
cache must contain Python 3.12, PyYAML and jsonschema. The benchmark needs
SQLite support through Python and a Linux Docker VM with cgroup v2
`memory.peak`. The recorded image IDs identify the database and packaged
`lj-ingest` binary. The Python overlay is mounted from this checkout.

```sh
bash docs/benchmarks/wave1/native/run.sh \
  "$snapshots/20261204T140218Z-db99040b0b9f" "$PWD/new-native-result.json"
```

The script makes a mode-0700 temporary directory, a UUID-named internal
network with no published ports, a new PostgreSQL data volume for each trial,
and disposable clients. It removes its resources on exit. Both containers
have a 2 GiB limit apiece. The run neither requires a database URL nor
accepts an existing database as a target.

Each baseline takes the first 32 full records in file order from each of the
X7 SP and federal files and one full act through each normal PR, RJ, BA, MG
and RS single-act manifest. The second handoff extends the two file prefixes
to 40 each. These 16 genuine additions make a controlled backfill workload.
The third handoff reopens the same bytes in a fresh process. The script
repeats all three phases from a newly migrated database. The five smaller
sources stay fixed through the native delta. File order makes the sample
reproducible and can favor particularly long or short laws.

`phase.py` times the packaged cron's `overlay.native.sync` entry point,
including hashing, validation, observation staging, native rendering, article
loading, BM25 verification and precomputation when documents are pending.
Database initialization, migrations, container startup and the measurement
queries sit outside the timer. The full-size overlay publisher and the native
incremental synchronizer implement different refresh strategies.

* `client_maxrss_bytes` is Linux's maximum resident set size for a waited-for
  child, converted from KiB. `client_cgroup_peak_bytes` covers the fresh
  client container including its child processes and charged cache.
* `db_cgroup_peak_bytes` is the database container's cumulative memory
  high-water mark since startup. It includes initialization, migrations and
  cache. Peaks for the two containers may occur at different times.
* `table_bytes` uses `pg_table_size` (including TOAST and auxiliary forks).
  `index_bytes` uses `pg_indexes_size`. Named index sizes are components.
  Database size includes migrated empty structures, helper tables and the
  observation journal. WAL bytes are the insert-LSN difference on the
  isolated cluster during sync, including background activity.
* Native sync verifies the expected article-version hashes against searchable
  BM25 rows before advancing its handoff. The harness also checks applied
  document counts and final table cardinality. Unchanged runs can generate
  WAL for temporary work and handoff bookkeeping.
