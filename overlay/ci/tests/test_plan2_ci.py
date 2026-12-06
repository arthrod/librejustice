"""The required check must cover both jobs and reject skipped or failed work."""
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
    for status in ("success", "failure", "skipped", "cancelled"):
        results = {"rust": {"result": "success"}, "overlay": {"result": status}}
        result = subprocess.run(
            ["bash", "-ec", command], cwd=tmp_path,
            env={**os.environ, "CHECKS": json.dumps(results), "GITHUB_SHA": "fixture"},
        )
        assert (result.returncode == 0) == (status == "success")
        ledger = json.loads((tmp_path / "ci-ledger.json").read_text())
        assert ledger == {"candidate": "fixture", "jobs": results}
