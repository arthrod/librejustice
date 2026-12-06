"""Prepare offline native handoffs in a new private directory (repository root as cwd)."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

snapshot, output = map(Path, sys.argv[1:])
base = output / "baseline"
delta = output / "refresh"
base.mkdir(mode=0o700)
delta.mkdir(mode=0o700)
registry = json.loads(Path("overlay/manifests/state-sources.json").read_bytes())
for uf in ("BA", "MG", "RS", "PR", "RJ"):
    sample = next(r["sample"] for r in registry if r["uf"] == uf)
    source = uf.lower() + "_estadual"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "overlay.ingest.core",
            "--source",
            source,
            "--raw-input",
            sample["path"],
            "--store-dir",
            str(base),
        ],
        check=True,
    )
    data = (base / (source + ".jsonl")).read_bytes()
    assert len(data.splitlines()) == 1
    (delta / (source + ".jsonl")).write_bytes(data)

snapshot_hashes = {
    "sp_estadual": "4141571c3ab6f5c54d23606e19b9fbf013d92c34e8859c31c0048ccedb522c83",
    "federal": "189c37501d9f3c742a644367cfa7002931e08b3948adc2728e4913beba6a66f2",
}
for source, pinned_hash in snapshot_hashes.items():
    rows = []
    with (snapshot / (source + ".jsonl")).open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != pinned_hash:
            raise ValueError(f"Unexpected X7 input for {source}")
        f.seek(0)
        for line in f:
            if json.loads(line).get("availability", "full_text") == "full_text":
                rows.append(line)
                if len(rows) == 40:
                    break
    assert len(rows) == 40
    for folder, count in ((base, 32), (delta, 40)):
        (folder / (source + ".jsonl")).write_bytes(b"".join(rows[:count]))

for folder in (base, delta):
    manifest = {}
    for path in sorted(folder.glob("*.jsonl")):
        data = path.read_bytes()
        manifest[path.stem] = {
            "rows": len(data.splitlines()),
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    (folder / "inputs.json").write_text(json.dumps(manifest, indent=2) + "\n")
