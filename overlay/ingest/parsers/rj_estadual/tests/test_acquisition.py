import json

from overlay.ingest.core.runner import REPO_ROOT
from overlay.ingest.parsers.rj_estadual.acquire import freeze


def test_record_all_index_rows_before_first_network_error(tmp_path):
    listing = REPO_ROOT / "overlay/fixtures/raw/rj_estadual/ordinary_laws_page_1.html.gz"
    def refused(*args):
        raise PermissionError("publisher denied request")
    import pytest
    with pytest.raises(PermissionError):
        freeze([listing], tmp_path, refused)
    planned = json.loads((tmp_path / "index.json").read_text())
    assert len(planned) == 15
    assert not list((tmp_path / "receipts").glob("*.json"))
