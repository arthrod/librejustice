import hashlib

import pytest

from overlay.ci.state_edition_coverage import EditionCoverage


def test_historical_gains_and_losses_use_official_ids_and_count_absent_rows():
    full = dict(availability="full_text", text="Operative provisions", source_url="https://example.test",
                capture={"role": "original_text", "sha256": "1" * 64})
    inventory = {"2": "A", "9": "A", "10": "A", "11": "B", "12": "C"}
    scan = EditionCoverage(inventory, {"9", "10", "11"})
    scan.observe("2", {"id_norma": "2", **full})
    scan.observe("9", {"id_norma": "9", **full, "capture": {}})
    scan.observe("10", {"id_norma": "10", "availability": "metadata_only"})
    report = scan.result()
    assert report["tiers"]["A"] == {"inventory": 3, "full_text": 1, "metadata_only": 1, "failed": 1}
    assert report["tiers"]["B"]["failed"] == report["tiers"]["C"]["failed"] == 1
    assert report["full_text_gains"] == {"A": 1, "B": 0, "C": 0}
    assert report["full_text_losses"] == {"A": 2, "B": 1, "C": 0}
    assert report["tier_a_full_text_gain_ids"] == ["2"]
    assert report["tier_a_full_text_loss_ids_sha256"] == hashlib.sha256(b"9\n10\n").hexdigest()


def test_unknown_duplicate_and_contradictory_official_id_are_fatal():
    scan = EditionCoverage({"1": "A"}, set())
    with pytest.raises(ValueError, match="Unknown"):
        scan.observe("2", {"id_norma": "2"})
    with pytest.raises(ValueError, match="mismatch"):
        scan.observe("1", {"id_norma": "2"})
    scan.observe("1", {"id_norma": "1"})
    with pytest.raises(ValueError, match="duplicate"):
        scan.observe("1", {"id_norma": "1"})
