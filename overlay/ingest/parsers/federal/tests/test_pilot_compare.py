import copy

import pytest

from overlay.ingest.parsers.federal.pilot_compare import compare_record, summarize_comparisons


def document(*articles, identity="urn:a"):
    return {
        "id": identity, "availability": "full_text", "text": "Act",
        "articles": [{"number": key, "text": value} for key, value in articles],
        "capture": {"role": "original_text", "sha256": "a" * 64, "media_type": "text/html"},
        "source_url": "https://legis.senado.leg.br/norma/1/publicacao/2",
    }


def test_same_count_and_duplicate_number_do_not_hide_loss_or_text_change():
    old = document(("1", "one"), ("1", "second"), ("2", "two"))
    new = document(("1", "one"), ("1", "Second"), ("3", "three"))
    row = compare_record(old, new, "DEC-sn")
    assert row["tier"] == "C"
    assert row["articles"]["added"] == [["3", 1]]
    assert row["articles"]["removed"] == [["2", 1]]
    assert row["articles"]["text_changed"] == [["1", 2]]
    assert row["articles"]["unchanged"] == 1
    assert row["baseline"]["articles_sha256"] != row["candidate"]["articles_sha256"]


def test_preserve_partial_articles_while_counting_evidence_demotion_and_alias():
    baseline = document(("1", "Norma"), identity="urn:a")
    baseline["discovery"] = {"id": "urn:old", "capture": {"sha256": "b" * 64}}
    partial = copy.deepcopy(baseline)
    partial.update(availability="metadata_only", publication_gaps=[{"reason": "partial_republication"}])
    partial["articles"][0]["versions"] = [{"status": "verified"}]
    row = compare_record(baseline, partial, "DEC-n")
    assert row["origin_id"] == "urn:old"
    assert row["articles"]["annotation_changed"] == [["1", 1]]
    result = summarize_comparisons([row])["by_tier"]["B"]
    assert result["transitions"] == {"full_text->metadata_only": 1}
    assert result["baseline_articles"] == result["candidate_articles"] == 1
    assert result["demotions"] == result["candidate_with_partial_articles"] == 1
    assert result["promotions"] == 0


def test_capture_and_discovery_loss_are_visible():
    baseline = document(("1", "ok"))
    baseline["discovery"] = {"id": "urn:old", "capture": {"sha256": "b" * 64}}
    candidate = document(("1", "ok"))
    del candidate["capture"]
    candidate["availability"] = "metadata_only"
    row = compare_record(baseline, candidate, "LEI-n")
    assert set(row["provenance_changed"]) == {"capture", "discovery"}
    assert row["baseline"]["publication_provenance"]
    assert not row["candidate"]["publication_provenance"]


def test_order_changes_without_counting_articles_as_removed_or_changed():
    baseline = document(("1", "a"), ("2", "b"))
    candidate = document(("2", "b"), ("1", "a"))
    row = compare_record(baseline, candidate, "DEC-n")
    assert row["articles"]["order_changed"]
    assert row["articles"]["unchanged"] == 2


def test_reject_silent_id_substitution_and_duplicate_origin():
    with pytest.raises(ValueError, match="identity"):
        compare_record(document(identity="a"), document(identity="b"), "DEC-n")
    row = compare_record(document(("1", "a")), document(("1", "a")), "DEC-n")
    with pytest.raises(ValueError, match="uplicate"):
        summarize_comparisons([row, {**row, "id": "urn:b"}])
