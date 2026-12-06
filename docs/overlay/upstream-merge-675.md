# Upstream merge rehearsal for #675

| Git input | Local object |
| --- | --- |
| Starting legislation branch | `ad16d9221bb98ccc9aa7164df58017f9738f15d1` |
| Pinned `upstream/main` | `d6f0ed3d6b26194d91d654a27a92dd7943a11b51` |
| Common ancestor before integration | `7197a5272f40a8e690d684a610ff7c8a34772b0f` |
| Two-parent merge, parents in the order above | `da451c87a0eeb8e88b4054790b8a6e5991f5ec1e` |

On the starting revision, the actual `make -C overlay merge-dry-run` target exited 2 with conflicts in `mcp/lj_mcp.py` and `mcp/test_lj_mcp.py`. The integration merge reproduced those two conflicts. Five Rust files merged automatically. After integration the same target created a detached worktree and reported `Already up to date.` because the pinned commit was its ancestor. Recomputing the automatic merge with `git merge-tree --write-tree --name-only da451c8^1 da451c8^2` returned tree `6634e96b5d2c238e4c2e66db2ff023b6375ce0ab`. Comparing that tree with the merge commit showed changes in exactly the two conflicted MCP files.

## MCP transport

The resolved adapter preserves upstream's three-element route result. Both searches POST their arguments as JSON. Article reads use GET and take the consultation date from the reader URL when the caller omits an explicit `as_of`. The fragment stays on the client. Upstream's REST schema checks cover POST bodies as well as GET parameters.

A loopback HTTP recorder received four calls from the actual stdio process through JSON-RPC `tools/call`. The decision search preserved its array filter, Unicode query and boolean false. The norm search sent its Unicode query in the POST body. The same Brazilian article URL produced GETs ending in `/52?as_of=2021-07-31` and, with an explicit override, `/52?as_of=2021-08-01`. All four JSON-RPC responses returned the recorder's structured content.

## Core guard

The full guard initially rejected 24 tracked files under `docs/benchmarks/wave1`. All 24 existed in the first parent and none in the upstream parent. Commit `842290a` moved the measurements, verifier and reproduction scripts to [docs/overlay/wave1](wave1/README.md), retaining their directory depth and updating links and commands. The standalone verifier reconciled the committed source hashes, coverage, historical deltas, native counts and search allocation. Independent review checked 28 relative Markdown links and the two baseline anchors. The allowlist, core guard and merge-dry-run script match the first parent byte for byte.

## Semantic changes outside the conflict markers

**Reader place.** Independent review followed the old GET and new POST paths for a norm query without a code or jurisdiction. GET supplied the Brazilian reader place. POST passed an empty place list to the counted-search engine, which fell back to `FR-M`. The upstream Python tests passed in that state. Commit `a64ccae` applies the overlay default at the counted-search call shared by REST and hosted MCP. The adapter forwards the original arguments and preserves named places, jurisdictions and codes. Ordinary builds compile the upstream module directly. Both modes retain upstream's empty-query listing and POST argument parser.

**Portuguese UI.** The merged Rust declarations have 1,274 public fields across 34 structs. The first-parent catalogue described 1,260. The schema extraction comparison failed although the existing catalogue passed its standalone lint. Commit `01afb6d` regenerated the schema, updated Portuguese translations and aligned the parity checks with the upstream legislative dossier, damages, source and API-guide changes. The three catalogue parts contain 405, 536 and 333 fields. The generated Portuguese catalogue compiled against the extracted Rust declarations, and an executable probe checked formatted dates, the year range and the API-guide POST example.

## Independent checks

A fresh local clone at `a64ccae` ran all 30 Python MCP tests, the full core guard, the actual merge-dry-run target and the Wave 1 verifier. Each benchmark JSON file matched the first parent byte for byte. A reviewer compiled the reader adapter and its build script against a recording executor. Twelve calls covered the bare, code, place and jurisdiction cases with `JL_OVERLAY` unset-equivalent, `0` and `1`. Only the bare Brazil-overlay case acquired `BR`. The recorder also checked date, source, scope, pagination, caller and budget forwarding. These checks exercised request construction and execution arguments without a live corpus database.

All 105 locale tests, the two targeted tier 1 and tier 3 catalogue checks, the schema extraction check and `make -C overlay lint-i18n` passed. Four tier 1 and tier 2 guard and rehearsal tests passed, including the fixtures that reject an external path and a conflicting merge.

The full local `make -C overlay test` completed with 924 tests passed, 87 subtests passed and one optional Pillow-dependent module skipped. All seven tests in that module passed separately with the local `jl-alesp-worker:latest` image, network disabled and the checkout mounted read-only. The target also verified 124 offline capture hashes and the contract test-first ancestry.

## Reproduce from this branch

With the pinned commit available at the local `upstream/main` ref, run these commands from the repository root.

```sh
git show -s --format='%H %P' da451c8
git merge-base --is-ancestor d6f0ed3d6b26194d91d654a27a92dd7943a11b51 HEAD
uv run --with pytest python -m pytest -q mcp/test_lj_mcp.py
uv run --with pyyaml python overlay/ci/core_diff_guard.py
make -C overlay merge-dry-run
make -C overlay lint-i18n test
python3 docs/overlay/wave1/verify.py
```
