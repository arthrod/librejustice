from overlay.ingest.core.runner import REPO_ROOT
from overlay.ingest.parsers.rj_estadual.pagination import enumerate_pages


def test_one_page_is_partial_and_cached_replay_has_same_ids(tmp_path):
    import gzip
    data = gzip.open(REPO_ROOT / "overlay/fixtures/raw/rj_estadual/ordinary_laws_page_1.html.gz").read()
    calls = []
    def serve(url, _):
        calls.append(url)
        return data
    result = enumerate_pages(tmp_path, limit=1, client=serve)
    assert result["complete"] is False and result["next_start"] == 15
    assert result["count"] == 15 and result["counts_by_year"] == {"1975": 14, "unknown": 1}
    assert len(calls) == 1
    assert enumerate_pages(tmp_path, limit=1) == result


def test_statuses_match_law_identity_and_receipts_across_sixteen_pages():
    archive = REPO_ROOT / "overlay/inventories/rj_estadual/ordinary-index"
    result = enumerate_pages(archive, limit=16)
    from collections import Counter
    assert Counter(s["status"] for s in result["statuses"].values()) == {"in_force": 197, "revoked": 27, "unknown": 1}
    law = result["statuses"]["f63f8ef885b7ba54032565ca0080435c"]
    assert law["evidence"]["value"] == "Revogado"
    assert law["evidence"]["sha256"].startswith("11b61cb5")
    assert law["retrieved_at"] == "2026-12-06T04:35:02.399698+00:00"
    url = result["records"]["f63f8ef885b7ba54032565ca0080435c"]["url"]
    assert url.lower().endswith("/f63f8ef885b7ba54032565ca0080435c?opendocument")
