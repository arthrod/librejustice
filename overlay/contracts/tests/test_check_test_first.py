from __future__ import annotations

import os
import subprocess
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parent / "check_test_first.sh"

TEST_FILE = "overlay/contracts/tests/test_contracts.py"
SCHEMA_FILES = [
    "overlay/contracts/source-manifest.schema.json",
    "overlay/contracts/normalized-document.schema.json",
    "overlay/contracts/sentinels.schema.json",
    "overlay/contracts/dated-lookups.schema.json",
]

# Deliberately inverted committer dates: the schema commit descends from the
# test commit but carries an older committer timestamp, so timestamps cannot
# encode ancestry.
TEST_COMMIT_DATE = "1700001000"
SCHEMA_COMMIT_DATE = "1700000000"


def _git(repo: Path, *args: str, committer_date: str | None = None) -> str:
    env = dict(os.environ)
    if committer_date is not None:
        env["GIT_COMMITTER_DATE"] = committer_date
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    return result.stdout


def _make_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q")
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "Test")
    return path


def _commit_test_file(repo: Path) -> None:
    test_file = repo / TEST_FILE
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("# placeholder test module\n", encoding="utf-8")
    _git(repo, "add", TEST_FILE)
    _git(
        repo,
        "commit",
        "-q",
        "-m",
        "add tests first",
        committer_date=TEST_COMMIT_DATE,
    )


def _commit_schema_files(repo: Path) -> None:
    for schema in SCHEMA_FILES:
        schema_path = repo / schema
        schema_path.parent.mkdir(parents=True, exist_ok=True)
        schema_path.write_text("{}\n", encoding="utf-8")
    _git(repo, "add", "overlay/contracts")
    _git(
        repo,
        "commit",
        "-q",
        "-m",
        "add schemas after tests",
        committer_date=SCHEMA_COMMIT_DATE,
    )


def _run_script(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT_PATH)],
        cwd=repo,
        capture_output=True,
        text=True,
    )


def test_ancestry_not_committer_timestamps_decides(tmp_path: Path) -> None:
    """A schema commit descending from the test commit but carrying an older
    committer date is correctly ordered; committer timestamps encode nothing
    about ancestry."""
    origin = _make_repo(tmp_path / "origin")
    _commit_test_file(origin)
    _commit_schema_files(origin)

    result = _run_script(origin)
    assert result.returncode == 0, result.stderr + result.stdout


def test_shallow_clone_recovers_full_history(tmp_path: Path) -> None:
    """In a depth-1 clone every file resolves to the grafted tip commit, which
    falsely reports simultaneous introduction; the check must obtain the full
    history before comparing first commits."""
    origin = _make_repo(tmp_path / "origin")
    _commit_test_file(origin)
    _commit_schema_files(origin)

    clone = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", f"file://{origin}", str(clone)],
        capture_output=True,
        text=True,
        check=True,
    )

    result = _run_script(clone)
    assert result.returncode == 0, result.stderr + result.stdout


def test_rejects_schema_introduced_before_test(tmp_path: Path) -> None:
    """Control: recovering full history must not weaken the ordering
    requirement; schemas committed before the tests still fail."""
    origin = _make_repo(tmp_path / "origin")
    _commit_schema_files(origin)
    _commit_test_file(origin)

    result = _run_script(origin)
    assert result.returncode != 0
    assert "not an ancestor" in result.stderr
