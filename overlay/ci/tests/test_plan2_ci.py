"""The required check must cover both jobs and reject skipped or failed work."""
import itertools
import json
import os
from pathlib import Path
import subprocess

import yaml


def test_required_gate_records_results_and_rejects_incomplete_checks(tmp_path):
    workflow = Path(__file__).resolve().parents[3] / ".github/workflows/ci.yml"
    jobs = yaml.safe_load(workflow.read_text())["jobs"]
    assert {"rust", "overlay", "gate"} <= jobs.keys()
    gate = jobs["gate"]
    assert gate["if"] == "always()"
    assert set(gate["needs"]) == {"rust", "overlay"}
    command = next(step["run"] for step in gate["steps"] if "run" in step)
    run_step, upload_step = gate["steps"]
    assert run_step["env"]["CHECKS"] == "${{ toJSON(needs) }}"
    assert upload_step["uses"].startswith("actions/upload-artifact@")
    assert upload_step["if"] == "always()"
    assert upload_step["with"]["path"] == "ci-ledger.json"
    outcomes = ("success", "failure", "skipped", "cancelled")
    for rust, overlay in itertools.product(outcomes, repeat=2):
        results = {"rust": {"result": rust}, "overlay": {"result": overlay}}
        result = subprocess.run(
            ["bash", "-ec", command], cwd=tmp_path,
            env={**os.environ, "CHECKS": json.dumps(results), "GITHUB_SHA": "fixture"},
        )
        assert (result.returncode == 0) == (rust == overlay == "success")
        ledger = json.loads((tmp_path / "ci-ledger.json").read_text())
        assert ledger == {"candidate": "fixture", "jobs": results}
