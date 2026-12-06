from overlay.ci.state_tier_coverage import reconcile


def test_absent_act_is_counted_against_official_tier_and_meta_has_reason():
    inventory = {"1": "A", "2": "A", "3": "B"}
    docs = [{"id_norma": "1", "availability": "metadata_only", "acquisition_status": "scan_only"},
            {"id_norma": "3", "availability": "full_text", "text": "Art. 1º",
             "capture": {"role": "original_text", "sha256": "a" * 64}, "source_url": "https://www.al.sp.gov.br/norma/3"}]
    result = reconcile(inventory, docs)
    assert result["A"] == {"inventory": 2, "full_text": 0, "metadata_only": 1, "failed": 1,
                           "reasons": {"scan_only": 1, "missing_publisher_act": 1}}
    assert result["B"]["full_text"] == 1
