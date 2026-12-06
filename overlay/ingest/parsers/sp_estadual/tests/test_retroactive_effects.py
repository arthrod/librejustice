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


def test_dated_provision_repeal_agrees_with_native_observation_boundary():
    from overlay.native.export import native_document

    doc = parse_act_html((RAW / "eval-6374.html").read_bytes(), MANIFEST,
                         fetched_at="2026-12-04T01:00:00Z")
    article = next(a for a in doc["articles"] if a["number"] == "29")
    assert article["status"] == "revoked"
    for day, expected in [("2026-12-03", "unknown"), ("2026-12-04", "revoked"),
                          ("2026-12-05", "revoked")]:
        assert resolve_article_at(doc, "29", day)["status"] == expected
    versions = next(a for a in native_document(doc)["articles"] if a["num"] == "29")["versions"]
    assert (versions[-1]["date_debut"], versions[-1]["status"]) == ("2026-12-04", "revoked")


def test_open_wording_is_not_proof_of_force_before_a_later_undated_repeal():
    doc = parse_act_html((RAW / "eval-6374.html").read_bytes(), MANIFEST,
                         fetched_at="2026-12-04T01:00:00Z")
    article = next(a for a in doc["articles"] if a["number"] == "29")
    article.update(history="verified", versions=[
        {"text": "Redação anterior.", "effective_from": "2010-01-01",
         "effective_to": None, "status": "in_force", "evidence": "publisher_note"},
    ])
    assert resolve_article_at(doc, "29", "2025-12-04")["status"] == "unknown"


def test_recovered_capture_retains_effects_evidence_for_native_reader():
    from overlay.ingest.parsers.sp_estadual.normalize import normalize, subject_key
    from overlay.native.export import native_document

    raw = gzip.decompress((RAW / "s4/decreto-lei-72588.html.gz").read_bytes())
    url = "https://www.al.sp.gov.br/repositorio/legislacao/decreto.lei/1969/decreto.lei-0B-28.10.1969.html"
    stamp = "2026-12-04T01:21:14.946366+00:00"
    uid = "urn:jl:sp_estadual:decreto.lei:1969-10-28;72588"
    base = dict(id=uid, id_norma="72588", source_id="sp_estadual", jurisdiction="br.sp.estadual",
                doc_type="decreto.lei", date="1969-10-28", number="0", publication_date="1969-10-29",
                source_url="https://www.al.sp.gov.br/norma/72588", status="revoked", text="", title="Decreto-lei")
    base["text"] = ("Dispõe sobre a aplicação do abono de que trata o Decreto-lei de 22 de setembro de 1969 "
                    "aos servidores das Secretarias dos Tribunais de Justiça e de Alçada Civil e Criminal, "
                    "e sobre medidas correlatas")
    doc = normalize(base, raw, url, sha256(raw).hexdigest(), stamp, catalog_subject=subject_key(base["text"]))
    assert doc["retroactive_effects_from"] == "1969-10-01"
    assert doc["commencement_date"] == "1969-10-29"
    assert "Efeitos retroativos declarados pelo ato: 1969-10-01." in native_document(doc)["articles"][0]["nota"]


def test_consolidated_replacement_cannot_backdate_retrospective_effects():
    raw = gzip.decompress((RAW / "s4/decreto-lei-72588.html.gz").read_bytes())
    pos = raw.lower().index(b"</body>")
    consolidated = raw[:pos] + b"<p><s>Redacao anterior.</s></p>" + raw[pos:]
    doc = parse_act_html(consolidated, MANIFEST, publication_date_override="1969-10-29")
    assert doc["consolidated"]
    assert "retroactive_effects_from" not in doc and "commencement_date" not in doc
