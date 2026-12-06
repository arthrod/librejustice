"""Exercise the reporting observer without a publisher or a live worker."""
import json

from overlay.ingest.parsers.sapl import ac_watch


def test_progress_milestones_and_completion(tmp_path):
    receipts = tmp_path / "receipts"
    receipts.mkdir()
    ids = list(range(105))
    (tmp_path / "draw.json").write_text(json.dumps({"ids": ids[:20], "tier_a_count": len(ids)}))
    steps = iter([19, 20, 99, 100, 105])
    checkpoints = []

    def next_receipts(_):
        for uid in ids[:next(steps)]:
            (receipts / f"{uid}.json").touch()

    def replay(_):
        n = len(list(receipts.glob("*.json")))
        checkpoints.append(n)
        return {"acquisition": {"pending": 105 - n, "captured": n}, "tier_a_count": 105}

    assert ac_watch.watch(tmp_path, 12, replay=replay, sleep=next_receipts, alive=lambda _: True) == "complete"
    assert checkpoints == [0, 20, 100, 105]
    snapshots = sorted((tmp_path / "checkpoints").glob("*.json"))
    assert len(snapshots) == 4
    last = json.loads(snapshots[-1].read_bytes())
    assert last["reason"] == "complete"
    assert last["report"]["acquisition"]["pending"] == 0


def test_worker_exit_snapshots_and_stops(tmp_path):
    (tmp_path / "draw.json").write_text(json.dumps({"ids": [1], "tier_a_count": 1}))
    def replay(_):
        return {"acquisition": {"pending": 1}, "tier_a_count": 1}
    assert ac_watch.watch(tmp_path, 1, replay=replay, alive=lambda _: False) == "worker_exited"
    assert json.loads(next((tmp_path / "checkpoints").glob("*.json")).read_bytes())["reason"] == "worker_exited"
