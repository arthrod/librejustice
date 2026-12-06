"""Normalize frozen, edition-scoped observations from state constitutional publishers."""
import hashlib
from pathlib import Path

from overlay.ingest.constitution_articles import edition_articles
from overlay.ingest.constitutions import replay

SECTION_TITLES = {
    "main": "Disposições permanentes",
    "transitional": "Ato das Disposições Constitucionais Transitórias",
}


def normalize_edition(record, manifest):
    source = manifest["source_id"]
    kind = record["doc_type"]
    date = record.get("promulgated_on") or record.get("promulgated") or record["promulgation_date"]
    if record.get("promulgation_witness", "") not in record["text"]:
        raise ValueError("Edition is missing the promulgation date witness")
    if record["jurisdiction"] != manifest["jurisdiction"]:
        raise ValueError("Edition jurisdiction differs from its manifest")
    observed = next(record[k] for k in ("fetched_at", "retrieved_at", "captured_http_date", "response_date")
                    if record.get(k))
    digest = record["source_sha256"]
    # Page excerpts can carry numbered witnesses without reproducing a whole act.
    pieces = [] if record["retained_scope"] == "selected_pages" else edition_articles(record)
    articles = [
        {**article, "title_path": SECTION_TITLES[article["section"]]}
        for article in pieces
    ]
    original = record.get("edition_kind") == "original_promulgation"
    evidence = {k: v for k, v in record.items() if k not in ("text", "jurisdiction", "doc_type", "status")}
    title = "Lei Orgânica do Distrito Federal" if kind == "lei_organica" else f"Constituição Estadual ({record['uf']})"
    text = record["text"]
    if record["representation"] == "publisher_html":
        from overlay.ingest.constitution_sp_articles import sp_body
        text = sp_body(record)
    return {
        "id": f"urn:jl:{source}:{kind}:{date};{digest}",
        "source_id": source, "jurisdiction": record["jurisdiction"], "doc_type": kind,
        "date": date, "number": "s/n", "title": f"{title} — {record['edition']} ({record['publisher']})",
        "articles": articles, "text": text if articles else "",
        "status": record["status"], "consolidated": not original,
        "availability": "full_text" if articles else "metadata_only",
        "edition_evidence": evidence, "source_url": record["source_url"], "fetched_at": observed,
        "capture": {
            "sha256": digest, "retrieved_at": observed,
            "media_type": "application/pdf" if record["representation"].startswith("pdf_") else "text/html",
            "role": "original_text" if original else "consolidated_text",
        },
        "licence": manifest["licence_note"], "schema_version": manifest["schema_version"],
    }


def parse(raw_input, manifest):
    folder = Path(raw_input)
    receipts = manifest["index_count_query"]["receipts"]
    paths = {p.relative_to(folder).as_posix(): p for p in folder.rglob("receipt.json")}
    if set(paths) != set(receipts):
        raise ValueError("Constitutional archive membership differs from the source manifest")
    documents = []
    for name, path in sorted(paths.items()):
        if hashlib.sha256(path.read_bytes()).hexdigest() != receipts[name]:
            raise ValueError(f"Constitutional edition receipt digest mismatch: {name}")
        record = replay(path)
        if manifest["source_id"] != f"{record['uf'].lower()}_constitutions" or record.get("id_norma"):
            raise ValueError("Edition belongs to another publisher inventory")
        record["receipt"] = f"{record['uf']}/{name}"
        documents.append(normalize_edition(record, manifest))
    ids = [doc["id"] for doc in documents]
    if sorted(ids) != sorted(manifest["core_set"]) or len(set(ids)) != len(ids):
        raise ValueError("Constitutional archive does not match its expected edition identities")
    return documents
