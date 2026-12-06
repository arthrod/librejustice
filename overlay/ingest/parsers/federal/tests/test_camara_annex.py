from copy import deepcopy
import json

import pytest

from overlay.ingest.parsers.federal.camara_annex import apply_reviewed, reviewed


def test_review_requires_exact_pdf_and_edition_and_preserves_other_gaps():
    entry = {"source_url": "pdf", "sha256": "pdfhash", "original_sha256": "original",
             "compiled_sha256": "compiled", "text": "ANEXO I\nAcre\t12,00", "heading": "ANEXO I", "pages": [1]}
    catalogue = {"reason": "catalogue_annex_requires_verification", "url": "pdf"}
    other = {"reason": "unverified_attachment"}
    original = {"capture": {"sha256": "original"}, "availability": "metadata_only",
                "publication_gaps": [catalogue, other], "text": "Art. 1", "articles": []}
    captures = {"pdf": {"sha256": "pdfhash"}}
    def apply(doc, role, files, raw=b"<table><tr><td>Acre</td><td>12,00</td></tr></table>"):
        return apply_reviewed(deepcopy(doc), role, files, raw, registry={"pdf": entry})
    assert apply(original, "original", {}) == original
    assert apply(original, "original", {"pdf": {"sha256": "other"}}) == original
    wrong_edition = {**original, "capture": {"sha256": "other"}}
    assert apply(wrong_edition, "original", captures) == wrong_edition
    doc = apply(original, "original", captures)
    assert doc["publication_gaps"] == [other]
    assert doc["availability"] == "metadata_only"
    assert doc["articles"][-1]["text"] == entry["text"]
    assert doc["text"] == "Art. 1\n\nANEXO I\nAcre\t12,00"
    compiled = {**original, "capture": {"sha256": "compiled"},
                "publication_gaps": [catalogue], "text": "Art. 1\n\nANEXO I\n\nAcre\n12,00"}
    doc = apply(compiled, "compiled", captures)
    assert doc["availability"] == "full_text"
    assert doc["text"] == compiled["text"] and doc["articles"] == []
    assert apply(compiled, "compiled", captures, b"<tr><td>Acre 12,00</td></tr>") == compiled
    with_different_value = {**compiled, "text": compiled["text"].replace("12,00", "120,00")}
    assert apply(with_different_value, "compiled", captures) == with_different_value



def test_edited_reviewed_transcript_is_rejected(tmp_path):
    entry = {**next(iter(reviewed().values())), "text": "altered table"}
    (tmp_path / "camara-annex-edited.json").write_text(json.dumps(entry))
    with pytest.raises(ValueError, match="transcript hash mismatch"):
        reviewed(tmp_path)
