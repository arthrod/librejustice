"""Combine independent Paraná publisher observations on unambiguous legal act identities."""
from collections import Counter, defaultdict
from datetime import date
import json

from overlay.ingest.core.runner import FailedRecord, InventoryResult
from overlay.ingest.parsers.pr_estadual.alep import validate_result, verified_response
from overlay.ingest.parsers.pr_estadual.status import mark_unverified, repeal_evidence


KINDS = {1: ("lei", "Lei"), 2: ("lei.complementar", "Lei Complementar"),
         5: ("emenda.constitucional", "Emenda Constitucional")}


def assembly_document(code, aid, rows, receipt, manifest):
    identities = {(r["numero"], r["ano"], r["data"]) for r in rows}
    if len(identities) != 1:
        raise ValueError("one ALEP publisher ID has conflicting law identities")
    number, year, raw_date = identities.pop()
    act_date = date.fromisoformat(raw_date[:10])
    captured = date.fromisoformat(receipt["fetched_at"][:10])
    if not 1800 <= year <= captured.year or act_date.year != year or act_date > captured:
        raise ValueError("publisher year outside plausible range for a promulgated act")
    if type(number) is not int or number < 1:
        raise ValueError("missing published law number")
    kind, label = KINDS[code]
    capture = {"sha256": receipt["sha256"], "media_type": "application/json", "role": "inventory",
               "retrieved_at": receipt["fetched_at"]}
    evidence = {"publisher_id": aid, "source_url": receipt["url"], "capture": capture,
                "legislative_outcomes": sorted({r["conclusaoMovimentacao"] for r in rows if r["conclusaoMovimentacao"]}),
                "movement_rows": len(rows)}
    return {
        "id": f"urn:lex:br;parana:estadual:{kind}:{act_date};{number}",
        "source_id": manifest["source_id"], "jurisdiction": manifest["jurisdiction"],
        "doc_type": kind, "number": str(number), "date": str(act_date), "title": f"{label} {number}/{year}",
        "ementas": sorted({r["ementa"] for r in rows if r["ementa"]}), "text": "", "articles": [],
        "availability": "metadata_only", "consolidated": False, "status": "unknown",
        "alep_evidence": evidence, "source_url": receipt["url"], "fetched_at": receipt["fetched_at"],
        "capture": capture, "licence": manifest["licence_note"], "schema_version": "1.1.0",
    }


def parse_assembly(root, manifest):
    ledger = json.loads((root / "receipts.json").read_bytes())
    documents, failures = [], []
    repeal_root = root / "repeals"
    receipts = json.loads((repeal_root / "receipts.json").read_bytes())
    seen = set()
    for code in KINDS:
        key = "all-1" if code == 1 else f"type-{code}"
        response, query = verified_response(root, ledger, key)
        probe, probe_query = verified_response(root, ledger, f"total-{code}")
        validate_result(probe, code, require_complete=False)
        total = probe["totalRegistrosSemLimitador"]
        if (probe_query != {"codigoTipoNormaLegal": code, "numeroMaximoRegistro": 1}
                or query != {"codigoTipoNormaLegal": code, "numeroMaximoRegistro": total}
                or response["totalRegistrosSemLimitador"] != total):
            raise ValueError("ALEP full capture disagrees with the independent type-total probe")
        groups = defaultdict(list)
        for row in validate_result(response, code):
            groups[row["codigo"]].append(row)
        if seen & groups.keys():
            raise ValueError("ALEP repeated an identifier across law types")
        seen.update(groups)
        for aid, rows in groups.items():
            try:
                doc = assembly_document(code, aid, rows, ledger[key], manifest)
                if str(aid) in receipts:
                    if "Revogada" not in doc["alep_evidence"]["legislative_outcomes"]:
                        raise ValueError("ALEP detail and list disagree about repeal")
                    doc["status_evidence"] = repeal_evidence(repeal_root, aid, doc, receipts[str(aid)])
                    doc["status"] = "revoked"
                documents.append(doc)
            except (TypeError, ValueError) as exc:
                failures.append(FailedRecord(f"alep-{aid}", str(exc), ledger[key]["url"]))
    return InventoryResult(len(seen), documents, failures, index_count=len(seen))


def combine(casa, assembly):
    documents = list(casa.documents)
    indexed = defaultdict(list)
    for doc in documents:
        indexed[doc.get("publisher_law_reference", doc["id"])].append(doc)
    occurrences = Counter(doc["id"] for doc in assembly.documents)
    linked = 0
    for doc in assembly.documents:
        identity = doc["id"]
        candidates = indexed.get(identity, [])
        if len(candidates) == 1 and occurrences[identity] == 1:
            candidates[0]["alep_evidence"] = doc["alep_evidence"]
            if "status_evidence" in doc:
                candidates[0].update(status=doc["status"], status_evidence=doc["status_evidence"])
            linked += 1
            continue
        if candidates or occurrences[identity] > 1:
            doc["publisher_law_reference"] = identity
            doc["id"] = f"urn:jl:pr_estadual:{doc['doc_type']}:{doc['date']};alep-{doc['alep_evidence']['publisher_id']}"
        documents.append(doc)
    for doc in documents:
        mark_unverified(doc)
    total = casa.inventory_count + assembly.inventory_count - linked
    failures = [*casa.failures, *assembly.failures]
    if len(documents) + len(failures) != total:
        raise ValueError("combined Paraná buckets no longer reconcile")
    return InventoryResult(total, documents, failures, index_count=total)
