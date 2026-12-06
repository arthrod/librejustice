from pathlib import Path
import subprocess
import sys

from overlay.ci import state_tier_coverage as coverage


def test_sources_presents_every_unit_and_tier_without_inventing_counts():
    html = coverage.coverage_html(None)
    ufs = "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split()
    assert html.count("<section ") == len(ufs)
    assert all(html.count(f'id="uf-{uf}"') == 1 for uf in ufs)
    assert "Distrito Federal" in html
    assert html.count("A, B e C") == 27
    tier = dict(inventory=11, full_text=8, metadata_only=2, failed=1,
                reasons={"scan_only": 2, "<unknown>": 1})
    report = dict(tiers={"A": tier}, updated_at="2026-12-05", inventory_sha256="abc", store_sha256="def")
    html = coverage.coverage_html(report)
    assert "<td>11</td><td>8</td><td>3</td>" in html
    assert "&lt;unknown&gt;" in html and "<unknown>" not in html
    assert "2026-12-05" in html and "abc" in html and "def" in html


def test_runtime_packages_gate_and_frozen_inventory():
    rules = (Path(__file__).resolve().parents[2] / "docker/Dockerfile.runtime.dockerignore").read_text()
    for path in ["overlay/ci/state_tier_coverage.py", "overlay/ci/alesp_sample.py",
                 "overlay/ci/full_content.py", "overlay/ci/annex_inventory.py",
                 "overlay/inventories/sp_estadual/normas.xml.gz", "overlay/inventories/sp_estadual/summary.json"]:
        assert "!" + path in rules.splitlines()


def test_native_sp_fragment_only_reports_the_mounted_snapshot():
    result = subprocess.run([sys.executable, "-m", "overlay.ci.state_tier_coverage", "--sp-html"],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "Níveis A, B e C — cobertura pendente." in result.stdout
    assert 'id="uf-' not in result.stdout
