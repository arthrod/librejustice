import gzip
from hashlib import sha256

from overlay.ingest.parsers.sp_estadual.alesp import (
    _build_amending_info_from_doc, parse_act_html, resolve_article_at,
)
from .test_article_boundaries import RAW, MANIFEST


def test_decreto_lei_72588_commences_on_publication_but_has_earlier_effects():
    raw = gzip.decompress((RAW / "s4/decreto-lei-72588.html.gz").read_bytes())
    assert sha256(raw).hexdigest() == "c6dea8259bd39749e5b9894ec151fd09ccb491c64766b76af0dc154db8b56864"
    doc = parse_act_html(raw, MANIFEST, publication_date_override="1969-10-29")
    assert doc["commencement_date"] == "1969-10-29"
    assert doc["retroactive_effects_from"] == "1969-10-01"
    assert resolve_article_at(doc, "1", "1969-10-28")["status"] == "not_yet_in_force"
    assert resolve_article_at(doc, "1", "1969-10-29")["status"] == "unknown"
    assert _build_amending_info_from_doc(doc).effective_from is None
