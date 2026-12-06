"""Read verified SAPL rows with the exact inventory page that supplied each one."""

from dataclasses import dataclass
from pathlib import Path

from .inventory import inspect, page_url


@dataclass(frozen=True)
class CapturedRow:
    row: dict
    page: int
    page_url: str
    page_sha256: str


def replay_inventory(uf: str, root: Path) -> tuple[dict, list[CapturedRow]]:
    """Replay a numbered collector cache or its gzip freeze without modifying either."""
    if uf not in ("ac", "al", "am", "ro"):
        raise ValueError("normalized SAPL replay supports ac, al, am and ro")
    captured = []

    def bind_page(number, digest, rows):
        url = page_url(uf, number)
        captured.extend(CapturedRow(row, number, url, digest) for row in rows)

    report, _ = inspect(uf, root, on_page=bind_page, verify_origin=True)
    conflicts = [error for error in report["errors"]
                 if error not in ("incomplete coverage", "final manifest missing",
                                  "acquisition has not completed revalidation")]
    if conflicts:
        raise ValueError("invalid SAPL inventory: " + ", ".join(conflicts))
    if not captured:
        raise ValueError("SAPL inventory has no verified pages")
    report["captured_pages"] = len(report["sha256"])
    report["page_sequence_complete"] = (not report["missing_pages"]
                                        and report["unique_ids"] == report["total_entries"])
    return report, captured
