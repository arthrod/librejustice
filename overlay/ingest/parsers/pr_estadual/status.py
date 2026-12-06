"""Read explicit ALEP repeal dispositions from independently frozen law details."""
import gzip
import hashlib
import json


def repeal_evidence(root, aid, doc, receipt):
    expected = f"http://webservices.assembleia.pr.leg.br/api/public/norma-legal/{aid}"
    body = gzip.decompress((root / f"{aid}.json.gz").read_bytes())
    if receipt["url"] != expected or hashlib.sha256(body).hexdigest() != receipt["sha256"]:
        raise ValueError("ALEP repeal receipt disagrees with captured act")
    response = json.loads(body)
    act = response.get("valor") or {}
    identity = act.get("codigo"), str(act.get("numero")), str(act.get("data"))[:10]
    if response.get("sucesso") is not True or identity != (aid, doc["number"], doc["date"]):
        raise ValueError("ALEP repeal record belongs to a different law")
    events = [event for event in act.get("movimentacoes", [])
              if event.get("codigoNormaLegal") == aid and event.get("tipo") == "REVOGADO(A)"
              and event.get("conclusao") == "Revogada"]
    if len(events) != 1:
        raise ValueError("missing unambiguous ALEP repeal disposition")
    event, = events
    return {"source_url": expected, "sha256": receipt["sha256"], "field": "movimentacoes.conclusao",
            "value": event["conclusao"], "publisher_event_id": event["codigo"],
            "retrieved_at": receipt["retrieved_at"],
            **({"publisher_note": event["observacao"]} if event.get("observacao") else {})}


def mark_unverified(doc):
    if doc["status"] == "unknown":
        doc["status_lookup"] = {"source_url": doc["source_url"], "sha256": doc["capture"]["sha256"],
                                "result": "not_verified"}
