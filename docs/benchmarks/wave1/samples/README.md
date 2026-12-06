# BA, MG and RS captured acts

The source tree at `4690325273789d06db13660e4e491335d47848d9` contains the three captured acts, their manifests, parsers and loader. The importer reads Bahia’s SEDUR HTML, Minas Gerais’s SEF tax-law HTML and the Rio Grande do Sul gazette PDF. The RS parser runs Poppler on all 168 pages to extract one act on page 5. MG’s separate 5,638-byte gzip inventory lists nine 2024 tax laws. The measured import processes the one law with a captured body.

From the repository root, with Python, PyYAML 6.0.3, jsonschema 4.25.1, SQLite FTS5/dbstat and Poppler on PATH, run

```sh
python docs/benchmarks/wave1/samples/measure.py .
```

Each invocation creates a private temporary directory and removes it on exit. For each phase it launches a new normal importer process per source in BA, MG, RS order. It then opens the normal overlay search snapshot in a fourth process. The replay reads the same source files into the populated store. The tool verifies unchanged corpus digests and checks that the FTS query matches all three acts. All six importer processes produce licence-status warnings recorded by the source manifests.

[result.json](result.json) records wall time including interpreter startup and the peak RSS reported by wait4 for each command. Concurrent host activity and OS file caching can affect the timings. The RSS figures are process peaks, not sums of simultaneous worker memory. File lengths give logical bytes. SQLite dbstat reports allocated pages including unused space on each page. The FTS shadow-table bytes and other objects are components of the database file. The search database is specific to this three-act store. No transaction log, production database, acquisition latency or statewide denominator is included.
