from pathlib import Path

NATIVE = Path(__file__).parent


def test_default_schedule_runs_only_legislation_sync():
    jobs = [line for line in (NATIVE / "crontab").read_text().splitlines()
            if line.strip() and not line.startswith("#")]
    assert len(jobs) == 3
    assert jobs[1:] == [
        f"{minute} 3 * * * cd /app && python3 -m overlay.native.inventory_refresh {source}"
        for minute, source in [(5, "sp_estadual"), (35, "federal")]
    ]
    assert "overlay.native.sync" in jobs[0]


def test_parked_modules_are_absent_from_the_legislation_build():
    assert not (NATIVE / "crontab.judiciary").exists()
    assert not (NATIVE / "pncp.py").exists()
    assert not (NATIVE.parent / "ingest/judiciary").exists()
