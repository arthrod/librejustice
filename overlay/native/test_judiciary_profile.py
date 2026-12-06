from pathlib import Path

NATIVE = Path(__file__).parent


def test_default_schedule_runs_only_legislation_sync():
    jobs = [line for line in (NATIVE / "crontab").read_text().splitlines()
            if line.strip() and not line.startswith("#")]
    assert len(jobs) == 1
    assert "overlay.native.sync" in jobs[0]


def test_opt_in_schedule_keeps_all_three_parked_jobs():
    schedule = NATIVE / "crontab.judiciary"
    assert schedule.is_file()
    jobs = [line for line in schedule.read_text().splitlines()
            if line.strip() and not line.startswith("#")]
    assert len(jobs) == 3
    for command in ("lj-ingest load-stj", "overlay.ingest.judiciary.refresh", "overlay.native.pncp"):
        assert sum(command in line for line in jobs) == 1
