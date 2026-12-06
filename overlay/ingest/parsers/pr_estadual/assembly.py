"""Combine independent Paraná publisher observations on unambiguous legal act identities."""
from collections import Counter, defaultdict
from datetime import date
import json
import re
import unicodedata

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
    evidence = {"publisher_id": aid, "reported_date": str(act_date), "source_url": receipt["url"], "capture": capture,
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
    receipt_file = repeal_root / "receipts.json"
    receipts = json.loads(receipt_file.read_bytes()) if receipt_file.exists() else {}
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


def summary_key(doc, summary):
    normalized = unicodedata.normalize("NFKD", summary.casefold())
    normalized = "".join(c for c in normalized if not unicodedata.combining(c))
    words = " ".join(re.findall(r"\w+", normalized))
    return (doc["doc_type"], doc["number"], words) if len(words) >= 30 else None


def combine(casa, assembly):
    documents = list(casa.documents)
    exact, summaries = defaultdict(list), defaultdict(set)
    for index, doc in enumerate(documents):
        exact[doc.get("publisher_law_reference", doc["id"])].append(index)
        key = summary_key(doc, doc.get("ementa", ""))
        if key:
            summaries[key].add(index)
    counts = Counter(doc["id"] for doc in assembly.documents)
    matches = {}
    for i, doc in enumerate(assembly.documents):
        candidates = exact.get(doc["id"], [])
        if len(candidates) == 1 and counts[doc["id"]] == 1:
            matches[i] = candidates[0], "type_number_date"
    claimed = {idx for idx, _ in matches.values()}
    proposed = {}
    for i, doc in enumerate(assembly.documents):
        if i in matches:
            continue
        candidates = set().union(*(summaries.get(summary_key(doc, e), set()) for e in doc["ementas"]))
        if len(candidates) == 1 and candidates.isdisjoint(claimed):
            proposed[i] = candidates.pop()
    proposals_per_target = Counter(proposed.values())
    for i, candidate in proposed.items():
        if proposals_per_target[candidate] == 1:
            matches[i] = candidate, "type_number_unambiguous_ementa"
    for i, doc in enumerate(assembly.documents):
        evidence = doc["alep_evidence"]
        if i in matches:
            index, basis = matches[i]
            existing = documents[index]
            evidence["match_basis"] = basis
            if doc["date"] != existing["date"]:
                evidence["date_relationship"] = ("matches_casa_civil_publication"
                                                 if doc["date"] == existing.get("publication_date")
                                                 else "differs_from_casa_civil_enactment")
            existing["alep_evidence"] = evidence
            if "status_evidence" in doc:
                existing.update(status=doc["status"], status_evidence=doc["status_evidence"])
        else:
            # ALEP's data field sometimes records publication instead of enactment.
            doc["date_basis"] = "alep_reported_date"
            doc["id"] = f"urn:jl:pr_estadual:{doc['doc_type']}:{doc['date']};alep-{evidence['publisher_id']}"
            documents.append(doc)
    for doc in documents:
        mark_unverified(doc)
    total = casa.inventory_count + assembly.inventory_count - len(matches)
    failures = [*casa.failures, *assembly.failures]
    if len(documents) + len(failures) != total:
        raise ValueError("combined Paraná buckets no longer reconcile")
    return InventoryResult(total, documents, failures, index_count=total)
