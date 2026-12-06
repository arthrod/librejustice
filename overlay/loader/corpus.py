"""Publish Brazilian store records in the upstream load-legal-corpus wire format."""

import fcntl
import hashlib
import json
import os
import re
import unicodedata
import tempfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker

from .snapshot import query, snapshot

OVERLAY = Path(__file__).resolve().parents[1]
CONFIG = json.loads((OVERLAY / "config/defaults.json").read_text())
SCHEMA = json.loads((OVERLAY / "contracts/normalized-document.schema.json").read_text())
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())


def documents(
    store_dir=None, state_dir=None, *, words=None, number=None, jurisdiction=None, kind=None
):
    path = snapshot(store_dir, state_dir, VALIDATOR.validate)
    from overlay.ingest.parsers.sp_estadual.alesp import safe_record

    for doc in query(path, words, number, jurisdiction, kind):
        yield safe_record(doc)


def export_versions(versions):
    if sum(v["effective_from"] is None for v in versions) > 1:
        raise ValueError("multiple versions with an open start")
    return [
        dict(
            date_debut=v["effective_from"],
            date_fin=v.get("effective_to"),
            status=v["status"],
            texte=v["text"],
        )
        for v in versions
    ]


def source_articles(doc):
    # Legacy 1.0 records can carry article bodies as strings. Never invent a
    # statutory number for unlabelled paragraphs.
    paragraphs = []
    for article in doc["articles"]:
        if isinstance(article, dict):
            yield article
            continue
        label = re.match(r"^\s*(?:art\.?|artigo)\s*(\d+(?:-[A-Za-z]+)?)", article, re.I)
        if label:
            yield {"number": label[1], "text": article}
        else:
            paragraphs.append(article)
    if paragraphs or not doc["articles"]:
        yield {"number": "body", "text": "\n".join(paragraphs) or doc["text"]}


def revocation_observed(doc, article):
    if doc.get("source_id") == "sp_estadual":
        from overlay.ingest.parsers.sp_estadual.alesp import provision_repeal_observation

        return provision_repeal_observation(doc, article)
    return doc.get("status_observed_at", doc["fetched_at"])[:10]


def revoked_article(doc, article):
    """Reconcile article windows with the publisher's observed act revocation."""
    observed = revocation_observed(doc, article)
    versions = []
    for version in sorted(article.get("versions", []), key=lambda item: item["effective_from"] or ""):
        start, end = version["effective_from"], version["effective_to"]
        if end and end < observed:
            versions.append(version)
        elif (not start or start <= observed) and version["status"] == "revoked":
            # The publisher already supplies a more precise start of revocation.
            versions.append({**version, "effective_to": None})
            return {**article, "versions": versions}
        elif not start or start < observed:
            # With no repeal date, the open wording cannot establish when the
            # revocation occurred. Keep the text available for inspection.
            before = date.fromisoformat(observed) - timedelta(days=1)
            status = "unknown" if version["status"] in {"in_force", "superseded"} else version["status"]
            versions.append({**version, "status": status, "effective_to": before.isoformat()})
    versions.append({
        "text": article["text"], "effective_from": observed, "effective_to": None,
        "status": "revoked", "status_observed_at": observed,
    })
    return {**article, "versions": versions}


def articles(doc):
    # The upstream index key is local to the document. As in its multi-piece
    # corpora, a bare number denotes the first (principal) provision. Annexes
    # and transitional parts often restart numbering at one.
    used = set()
    repeats = Counter()
    for article in source_articles(doc):
        if doc.get("source_id") == "sp_estadual" and article.get("versions"):
            from overlay.ingest.parsers.sp_estadual.alesp import version_status

            article = {**article, "versions": [
                {**version, "status": version_status(doc, version)} for version in article["versions"]
            ]}
        if doc.get("status") == "revoked" or article.get("status") == "revoked":
            article = revoked_article(doc, article)
        number = (
            unicodedata.normalize("NFKD", article["number"])
            .encode("ascii", "ignore")
            .decode()
            .lower()
        )
        number = re.sub(r"[^a-z0-9()]+", "-", number).strip("-")
        if number in used:
            path = article.get("title_path", "")
            section = hashlib.sha256(path.encode()).hexdigest()[:16]
            key = f"jl-section-{section}-{number}"
            repeats[key] += 1
            if repeats[key] > 1:
                key += f"-{repeats[key]}"
            yield {**article, "article_key": key}
        else:
            used.add(number)
            yield article


def observed_topic(article):
    # Capture a descriptive noun phrase from the source's enumeration or
    # statement of scope, never the list of obligations that follows it.
    phrase = re.search(
        r"\b(?:seguintes|sujeit[oa]s? (?:aos?|às?|a)(?: seguintes)?|dispõe sobre|trata d[aeo]|estabelece regras para)\s+([^:;.\n]+)",
        article["text"],
        re.IGNORECASE,
    )
    if phrase:
        subject = re.split(
            r"[,()]|\b(?:aplicáveis|previst[oa]s?|disciplinad[oa]s?|que|deverá|será)\b",
            phrase[1],
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0].strip()
        if 1 <= len(subject.split()) <= 8:
            return subject
    return None


def dated_history_warning(when, act_date):
    if act_date and when < act_date:
        return (f"A consulta de {when} é anterior à data do ato ({act_date}). "
                "O histórico disponível não comprova a aplicação desta regra nessa data.")
    return f"O histórico disponível não permite confirmar a redação vigente em {when}."


def transcription_note(doc, article):
    if doc.get("publisher_edition_note"):
        return doc["publisher_edition_note"]
    if (doc["source_id"] == "ac_estadual" and doc.get("facsimile", {}).get("transcription_sha256")
            and article["number"].startswith("anexo-")):
        return f"Consulte a disposição das colunas no documento original da Assembleia Legislativa do Acre: {doc['source_url']}"
    methods = {"ocr_por", "pdf_with_ocr_por", "publisher_budget_grid"}
    transcription = doc.get("transcription") or {}
    if (doc.get("extraction_method") in methods
            or article.get("extraction_method") in methods
            or transcription.get("quality") == "machine_transcription_unreviewed"
            or article.get("table_transcription_quality") == "machine_transcription_unreviewed"):
        return "Texto obtido por reconhecimento óptico (OCR). Confira a publicação oficial."
    if article["number"] in {"anexos", "body"} and (
        transcription.get("table_quality") == "machine_transcription_unreviewed"
        or any(asset.get("status") == "transcribed" and asset.get("extraction_method") in methods
               for asset in doc.get("attachment_captures", ()))
    ):
        return "Inclui texto obtido por reconhecimento óptico (OCR). Confira a publicação oficial."
    return None


def gazette_table_note(doc, article):
    if article.get("table_transcription_quality") == "machine_transcription_unreviewed":
        pages = {region["page"] for region in article["gazette_table_regions"]}
    elif article["number"] == "body" and doc.get("transcription", {}).get("table_quality") == "machine_transcription_unreviewed":
        pages = {leaf["page"] for leaf in doc.get("gazette_pages", ())}
    else:
        return ""
    sources = [f"Diário Oficial, p. {leaf['page']}: {leaf['source_url']}"
               for leaf in doc.get("gazette_pages", ()) if leaf["page"] in pages]
    return "\n".join(["As tabelas foram transcritas por OCR e aguardam revisão. Confira os valores nas páginas originais.", *sources])


def corpus_document(doc):
    observation_date = None if doc["fetched_at"] == "unrecorded" else doc["fetched_at"][:10]
    situation = None
    if doc["source_id"] == "sp_estadual":
        from overlay.ingest.parsers.sp_estadual.alesp import SITUATIONS, safe_record

        code = doc.get("source_situation")
        situation = SITUATIONS.get(code)
        doc = safe_record(doc)
    commencement = doc.get("commencement_date")
    output = []
    for article in articles(doc):
        entry = {"num": article["number"], "title_path": article.get("title_path", "")}
        if "article_key" in article:
            entry["num_key"] = article["article_key"]
        if article.get("versions"):
            entry["versions"] = export_versions(article["versions"])
        elif doc["status"] in {"revoked", "unknown"}:
            # A monoversion import implicitly becomes VIGUEUR in lj-ingest.
            # The retrieval date proves the observed status on that day only.
            entry["versions"] = [
                dict(
                    date_debut=observation_date,
                    date_fin=None,
                    status=doc["status"],
                    texte=article["text"],
                )
            ]
        else:
            entry["texte"] = article["text"]
        if not article.get("versions"):
            entry["nota"] = (
                f"Redação observada na fonte em {observation_date}. "
                "O início do intervalo marca a observação. O histórico anterior é desconhecido."
                if observation_date else "Data da consulta e histórico anterior desconhecidos."
            )
            if topic := observed_topic(article):
                entry["nota"] += f" A cópia consultada menciona {topic}."
        if doc["status"] == "revoked" or article.get("status") == "revoked":
            subject = "ato" if doc["status"] == "revoked" else "dispositivo"
            observed = revocation_observed(doc, article)
            if doc["source_id"] == "sp_estadual" and subject == "ato":
                from overlay.ingest.parsers.sp_estadual.alesp import status_observation_date
                if observed < status_observation_date(doc):
                    subject = "dispositivo"
            entry["nota"] = f"Na consulta de {observed}, o {subject} constava como revogado."
        if doc["source_id"] == "federal":
            for i in doc.get("status_evidence", {}).get("vide_indexes", []):
                link = doc["act_history"][i]
                target = link.get("codnormaposterior")
                if target and link.get("edicao"):
                    entry["nota"] = "\n".join(filter(None, (entry.get("nota"),
                        f"{link['comentario']} (Senado Federal, edição {link['edicao']}). "
                        f"https://legis.senado.leg.br/dadosabertos/legislacao/{target}")))

        if (doc["source_id"] == "sp_estadual" and commencement and doc.get("publication_date")
                and doc["publication_date"] < commencement and not article.get("versions")
                and entry.get("versions")):
            end = date.fromisoformat(commencement) - timedelta(days=1)
            entry["versions"].insert(0, dict(date_debut=doc["publication_date"], date_fin=end.isoformat(),
                                             status="not_yet_in_force", texte=article["text"]))
            entry["versions"][-1]["date_debut"] = max(commencement, entry["versions"][-1]["date_debut"])
        if situation:
            entry["nota"] = "\n".join(filter(None, (entry.get("nota"), f"Situação na ALESP: {situation}.")))
        if commencement:
            entry["nota"] = "\n".join(filter(None, (
                entry.get("nota"), f"Início de vigência do ato: {commencement}."
            )))
        if disclosure := transcription_note(doc, article):
            entry["nota"] = "\n".join(filter(None, (entry.get("nota"), disclosure)))
        if effects := doc.get("retroactive_effects_from"):
            entry["nota"] = "\n".join(filter(None, (entry.get("nota"),
                f"Efeitos retroativos declarados pelo ato: {effects}.")))
        if note := gazette_table_note(doc, article):
            entry["nota"] = "\n".join(filter(None, (entry.get("nota"), note)))
        output.append(entry)
    publisher = urlsplit(doc["source_url"]).hostname or ""
    official = publisher.endswith((".leg.br", ".gov.br", ".jus.br")) or publisher == "www.imprensaoficial.com.br"
    return dict(
        text_uid=doc["id"],
        title=doc["title"],
        nature=doc["doc_type"],
        jurisdiction=CONFIG["jurisdiction"],
        source=doc["source_id"],
        language=CONFIG["locale"].split("-")[0],
        translation=doc.get("translation") or ("officiel" if official else "non_officiel"),
        articles=output,
        date_texte=doc["date"],
        # lj-ingest uses this only for mono-version articles. The snapshot
        # is evidence of the wording on its fetch date, not on enactment.
        effect_date=observation_date,
        source_url=doc["source_url"],
        source_asof=observation_date,
    )


def export_corpus(store_dir=None, state_dir=None):
    """Validate the full snapshot before replacing any published documents."""
    state = Path(state_dir or os.environ["LIBREJUSTICE_STATE_DIR"])
    dest = state / "ingest/corpus"
    dest.mkdir(parents=True, exist_ok=True)
    with (dest.parent / ".jl-export.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
            staged = Path(temp)
            for doc in documents(store_dir, state):
                name = "jl-" + hashlib.sha256(doc["id"].encode()).hexdigest() + ".json"
                (staged / name).write_text(
                    json.dumps(corpus_document(doc), ensure_ascii=False)
                )
            names = sorted(p.name for p in staged.iterdir())
            for name in names:
                (staged / name).replace(dest / name)
            for stale in set(dest.glob("jl-*.json")) - {dest / name for name in names}:
                stale.unlink()
    return [dest / name for name in names]
