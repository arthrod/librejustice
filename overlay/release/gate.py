"""Build and validate Plan 2 source review packets from exact JSONL bytes."""
import argparse
from datetime import date
import hashlib
import json
import re
from pathlib import Path

STATES = set("ac al ap am ba ce df es go ma mt ms mg pa pb pr pe pi rj rn rs ro rr sc sp se to".split())
STATE_A = {"lei", "lei.complementar", "constituicao", "emenda.constitucional"}
FEDERAL_A = STATE_A | {"decreto.lei", "medida.provisoria", "codigo"}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def packet(path, commit, inventory_file=None):
    source = path.stem
    uf = source.split("_")[0]
    federal = source == "federal"
    if not federal and (uf not in STATES or source != uf + "_estadual"):
        raise ValueError("unknown legislative source")
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("expected the full candidate commit")
    kinds = FEDERAL_A if federal else STATE_A
    if uf == "df":
        kinds = kinds | {"lei.organica", "lei_organica"}
    jurisdiction = "br.federal" if federal else f"br.{uf}.estadual"
    corpus = hashlib.sha256()
    inventory = {}
    with path.open("rb") as rows:
        for line, raw in enumerate(rows, 1):
            corpus.update(raw)
            act = json.loads(raw)
            if act["source_id"] != source or act["jurisdiction"] != jurisdiction:
                raise ValueError("corpus contains a different source or jurisdiction")
            if act["doc_type"] in kinds:
                uid = act["id"]
                if uid in inventory:
                    raise ValueError("duplicate Tier A identity")
                inventory[uid] = dict(line=line, row_sha256=hashlib.sha256(raw).hexdigest(),
                                      **{k: act.get(k) for k in ("id", "doc_type", "title", "source_url",
                                         "date", "publication_date", "status", "availability")})
    size = 60 if source in {"federal", "sp_estadual"} else 20
    if len(inventory) < size:
        raise ValueError(f"{source} has fewer than {size} Tier A acts")
    frozen = digest(sorted(inventory))
    binding = dict(source=source, commit=commit, corpus_sha256=corpus.hexdigest(),
                   inventory_sha256=frozen, inventory_count=len(inventory))
    if inventory_file is not None:
        frozen_inventory = json.loads(inventory_file.read_bytes())
        if (frozen_inventory["source"] != source
                or sorted(frozen_inventory["ids"]) != sorted(inventory)):
            raise ValueError("independent frozen Tier A inventory mismatch")
    seed = digest(binding)
    chosen = sorted(inventory, key=lambda uid: digest([seed, uid]))[:size]
    acts = [dict(inventory[uid], checks=dict.fromkeys(("text", "dates", "status"), "pending"))
            for uid in chosen]
    return dict(binding, acts=acts, decision="pending")


def authorize(expected, reviewed, reviewers=None, consent=None):
    """Review and consent come from independently controlled read-only inputs."""
    if reviewed.get("decision") != "approved":
        raise ValueError("source review pending or failed")
    lawyer = reviewed.get("oab", "")
    identity = reviewers.get(lawyer, {}) if reviewers is not None else None
    if (not re.fullmatch(r"[A-Z]{2}/[1-9][0-9]*[A-Z]?", lawyer)
            or lawyer[:2].lower() not in STATES or not reviewed.get("reviewer")
            or (identity is not None and (identity.get("name") != reviewed["reviewer"]
                or not identity.get("verification_evidence")))):
        raise ValueError("reviewer lacks independently verified OAB registration")
    if date.fromisoformat(reviewed["review_date"]) > date.today():
        raise ValueError("future review date")
    acts = reviewed["acts"]
    if any(a["checks"] != dict.fromkeys(("text", "dates", "status"), "correct") for a in acts):
        raise ValueError("incorrect or incomplete act decision")
    normalized = {**reviewed, "decision": "pending", "acts": [
        dict(a, checks=dict.fromkeys(("text", "dates", "status"), "pending")) for a in acts]}
    for key in ("oab", "reviewer", "review_date"):
        normalized.pop(key)
    if normalized != expected:
        raise ValueError("review does not match the frozen candidate")
    if consent is not None and consent.get(expected["source"]) != digest(reviewed):
        raise ValueError("missing explicit source decision for this exact review")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("commit")
    parser.add_argument("--inventory", type=Path, help="independently frozen source and Tier A IDs")
    args = parser.parse_args()
    print(json.dumps(packet(args.corpus, args.commit, args.inventory), ensure_ascii=False, indent=2))
