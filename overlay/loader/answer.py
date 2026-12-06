"""Extract a provision and its dated evidence from the local Brazilian corpus."""

import json
import re
import unicodedata
from datetime import date
from functools import cache

from overlay.ingest.core.store import now_iso_utc, resolve_store_dir
from .corpus import CONFIG, OVERLAY, SCHEMA, VALIDATOR, articles, dated_history_warning, documents, observed_topic, transcription_note

MESSAGES = json.loads((OVERLAY / "locales/pt-BR/jl.json").read_text())["jl"]
STOP = set(
    (
        "a as o os um uma de do dos da das no nos na nas e em por para que qual quais como sobre "
        "art artigo lei onde encontro leio texto numero base esta estao trata dispoe segundo "
        "regula sao paulo estado estadual paulista municipio municipal federal qual era passou reune regras"
    ).split()
)


def fold(text):
    return "".join(
        c
        for c in unicodedata.normalize("NFKD", text.lower())
        if not unicodedata.combining(c)
    )


def tokens(text):
    return set(re.findall(r"[a-z0-9]+", fold(text))) - STOP


def concepts(words):
    # Match common Portuguese inflections without changing the quoted source.
    return {
        word[:-1] if len(word) > 4 and word.endswith("s") else word for word in words
    }


def subject_line(doc):
    # Official HTML/PDF often opens with institutional and instrument headings.
    # The ementa follows these headings and identifies the regulated subject.
    lines = [part.strip() for part in doc.get("text", "")[:4500].splitlines() if part.strip()]
    opening = ""
    for line in lines[:10]:
        plain = fold(line)
        if re.fullmatch(r"\(ultima atualizacao\s*:[^)]*\)", plain):
            continue
        if re.match(r"^(?:camara dos deputados|centro de documentacao|senado federal|presidencia da republica"
                    r"|subchefia para assuntos|casa civil|ministerio da fazenda)\b", plain):
            continue
        if re.match(r"^(?:decreto(?:-lei)?|lei(?: complementar)?|resolucao(?: cvm)?|instrucao(?: cvm)?|deliberacao(?: cvm)?)\s+(?:n[ºo°.]*\s*)?[0-9]", plain):
            continue
        opening = line
        break
    attribution = (r";|\b(?:de acordo com|nos termos d[oa]|e revoga)\b"
                   r"|,\s*que\s+(?:aprova|institui|disciplina|estabelece)\b"
                   r"|,\s*(?:criad[oa]s?|instituíd[oa]s?|previst[oa]s?|definid[oa]s?)"
                   r"(?:,\s*respectivamente,)?\s+(?:pel[oa]s?|n[oa]s?)\s+(?:arts?\.|artigos?|lei|decreto)")
    return re.split(attribution, opening, maxsplit=1, flags=re.I)[0]


def subject_words(opening):
    words = concepts(tokens(opening))
    # Names such as "Código de Navegação e Portos" can also be requested by initials.
    named = r"\b[A-ZÀ-Ý][a-zà-ÿ]+(?:\s+(?:(?:d[aeo]s?|e)\s+)?[A-ZÀ-Ý][a-zà-ÿ]+){1,7}"
    for phrase in re.findall(named, opening):
        initials = "".join(word[0] for word in phrase.split() if word[0].isupper())
        if len(initials) >= 3:
            words.add(fold(initials))
    return words


def requested_kind(text):
    match = re.search(r"\b(emenda constitucional|lei organica|lei complementar|lei ordinaria|lei delegada|decreto[- ]lei|"
                      r"decreto legislativo|constituicao|resolucao|instrucao|deliberacao|decreto|lei)\b", text)
    if not match:
        return None
    return {"lei organica": "lei_organica"}.get(match[0], re.sub("[- ]", ".", match[0]))


ARTICLE_REFERENCE = re.compile(
    r"\b(?:arts?\.?|artigos?)\s*(\d+(?:-[a-z]+)?)o?\b(?:,\s*(?:inciso\s+)?([ivxlcdm]+)\b)?"
)
ATTACHMENT_REFERENCE = re.compile(r"\b(tabela|anexo)\b(?:\s+([ivxlcdm]+|[0-9]+|unico|unica)\b|(?=\s+da\s+lei\b|$))")
LAW_REFERENCE = re.compile(
    r"\b(?:lei(?:[ -](?:complementar|ordinaria|delegada)| municipal| estadual| federal)?|decreto(?:-lei)?|"
    r"resolucao(?: cvm)?|instrucao(?: cvm)?)\s+(?:n(?:o|umero)?[.°]?\s*)?([0-9]+(?:\.[0-9]+)*)"
    r"(?:\s*/\s*(\d{4})\b)?"
)


@cache
def federal_aliases():
    registry = OVERLAY.parent / "packages/lj-norm/data/legal_aliases.json"
    return {
        fold(row["alias"]): row["canonical_text_uid"]
        for row in json.loads(registry.read_text(encoding="utf-8"))
        if row.get("canonical_text_uid", "").startswith("urn:lex:br:federal:")
    }


def partial_observation(text, article_number, store_dir, jurisdiction):
    """Read an explicitly named federal republication without indexing its passages."""
    if jurisdiction not in (None, "br.federal") or not article_number:
        return None
    text = re.sub(r"(?<=\d)\.(?=\d)", "", text)
    identifiers = {uid for alias, uid in federal_aliases().items()
                   if re.search(r"\b" + re.escape(alias) + r"\b", text)}
    references = list(LAW_REFERENCE.finditer(text))
    if len(identifiers) > 1 or len(references) > 1 or not (identifiers or references):
        return None
    reference = references[0] if references else None
    if re.search(r"\b(?:municipal|estadual)\b", text):
        return None
    path = resolve_store_dir(store_dir) / "federal.jsonl"
    if not path.is_file():
        return None
    match = None
    seen = False
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            doc = json.loads(line)
            if identifiers and doc["id"] not in identifiers:
                continue
            if reference and (doc["number"].replace(".", "") != reference[1]
                              or doc["doc_type"] != requested_kind(reference[0])
                              or (reference[2] and doc["date"][:4] != reference[2])):
                continue
            if seen:
                return None
            seen = True
            VALIDATOR.validate(doc)
            if (doc["availability"] != "metadata_only" or doc["jurisdiction"] != "br.federal"
                    or doc["source_id"] != "federal"
                    or doc.get("capture", {}).get("role") != "original_text"
                    or {"reason": "partial_republication"} not in doc.get("publication_gaps", [])):
                continue
            for art in doc["articles"]:
                if (isinstance(art, dict) and art["number"] == article_number
                        and art.get("history") == "unavailable" and not art.get("versions")):
                    if match is not None:
                        return None
                    match = doc, art
    return match


def retrieve(question, jurisdiction, store_dir, *, current_query=True):
    text = fold(question)
    words = tokens(question)
    # Citizens describe the transaction; the provision uses the legal name
    # of the right. Require both distance and withdrawal signals, since a
    # defect claim may concern an online purchase too.
    remote = words & {
        "internet",
        "online",
        "distancia",
        "virtual",
        "telefone",
        "domicilio",
    }
    withdrawal = any(
        word.startswith(("devolv", "devolu", "arrepend", "desisti")) for word in words
    )
    if remote and withdrawal:
        words.update(
            ("desistir", "contrato", "arrependimento", "estabelecimento", "domicilio")
        )
    if "zoneamento" in words:
        words.update(("parcelamento", "ocupacao", "solo"))
    article_num = ARTICLE_REFERENCE.search(text)
    if "republicacao parcial" in text:
        if (current_query or not article_num or len(ARTICLE_REFERENCE.findall(text)) != 1
                or re.match(r"\s*(?:,|e|a|ao|até|ate|-)\s*\d", text[article_num.end():])):
            return None
        article = article_num[1]
        if article_num[2]:
            article += ", " + article_num[2].upper()
        return partial_observation(text, article, store_dir, jurisdiction)
    attachment_scope = None
    if article_num:
        following = re.match(r"\s+(?:do|da|no|na)\s+", text[article_num.end():])
        if following:
            attachment_scope = ATTACHMENT_REFERENCE.match(text, article_num.end() + following.end())
    attachment = ATTACHMENT_REFERENCE.search(text) if not article_num else None
    attachment_number = "-".join(filter(None, attachment.groups())) if attachment else None
    law_reference = LAW_REFERENCE.search(text)
    query = concepts(words)
    stated_scope = set(re.findall(r"\b(?:estadual|municipal|federal)\b", text))
    best = None
    best_score = (0, 0)
    kind = requested_kind(law_reference[0] if law_reference else text)
    amendment_terms = r"\b(?:alter|acrescent|revog|modific|emend|prorrog|nova redacao)"
    asks_change = re.search(amendment_terms, text) is not None
    wanted_number = law_reference[1].replace(".", "") if law_reference else None
    for doc in documents(
        store_dir, words=words, number=wanted_number, jurisdiction=jurisdiction, kind=kind
    ):
        if jurisdiction and doc["jurisdiction"] != jurisdiction:
            continue
        if law_reference and law_reference[2] and str(doc.get("year") or (doc.get("date") or "")[:4]) != law_reference[2]:
            continue
        title_matches = query & concepts(tokens(doc["title"]))
        type_matches = query & concepts(tokens(doc.get("doc_type", "")))
        # The class and regulator already contribute through the title. Mentioning
        # another resolution in an amendment is not a substantive subject match.
        topic = query - type_matches - concepts(tokens(jurisdiction or ""))
        opening = subject_line(doc)
        scope_terms = subject_words(opening)
        subject_matches = topic & scope_terms
        # The jurisdiction also distinguishes laws that expressly regulate the
        # whole administration from laws limited to a subject such as taxation.
        scope_matches = stated_scope & set(re.findall(r"\w+", fold(opening)))
        # Older captures begin with article 1 and omit the ementa. A statute
        # expressly covering procedures without specific legislation has
        # residual scope even when its heading is missing.
        if re.search(r"\bprocedimentos? administrativos?\b", fold(opening)):
            scope_terms.add("processo")
        residual_scope = bool(topic and topic <= scope_terms and re.search(
            r"\b(?:sem|nao (?:tenham|haja)) disciplina legal especifica\b", fold(opening)
        ))
        if residual_scope:
            subject_matches = topic & scope_terms
        amendment = re.match(r"(?:alter[ae]|acrescenta|revoga|modifica|prorroga|da nova redacao)\b", fold(opening))
        constitutive = re.match(r"(?:aprova|institui|cria)\b", fold(opening))
        scope_score = 4 if amendment and asks_change else int(bool(constitutive and not asks_change))
        if amendment and not asks_change:
            # The act being amended can regulate a broader subject than this amendment.
            subject_matches = set()
        number = doc["number"].replace(".", "")
        if law_reference and law_reference[1].replace(".", "") != number:
            continue
        number_match = number in re.findall(r"\d+", text.replace(".", ""))
        for article in articles(doc):
            if attachment_number and fold(article["number"]) != attachment_number:
                continue
            if attachment_scope:
                path = fold(article.get("title_path", ""))
                headings = (ATTACHMENT_REFERENCE.match(part.strip()) for part in path.split(">"))
                if not any(h and h.groups() == attachment_scope.groups() for h in headings):
                    continue
            if article_num:
                target = article_num[1]
                if article_num[2]:
                    target += ", " + article_num[2]
                number_pattern = re.escape(target) + r"(?:$|,)"
                if not re.match(number_pattern, fold(article["number"])):
                    continue
            score = (
                len(query & concepts(tokens(article["text"])))
                + 5 * len(title_matches)
                + len(query & concepts(tokens(article.get("title_path", ""))))
                + 5 * len(type_matches)
                + 4 * len(subject_matches)
                + (2 if residual_scope else 0)
                + 15 * number_match
                + (scope_score + 2 * len(scope_matches) if subject_matches else 0)
            )
            # An unqualified request for the constitution names the current charter.
            current_charter = (current_query and kind == "constituicao" and
                               query == {"constituicao"} and doc.get("status") == "in_force")
            score = (int(current_charter), score)
            if score > best_score:
                best, best_score = (doc, article), score
    return best


def evidence(doc, article, when, historical):
    history = article.get("history", "unavailable")
    detail = dict(
        doc_id=doc["id"],
        article=article["number"],
        history=history,
        effective_from=None,
        effective_to=None,
        status="unknown",
    )
    if "article_key" in article:
        detail["article_key"] = article["article_key"]
    if article.get("title_path"):
        detail["title_path"] = article["title_path"]
    for version in article.get("versions", []):
        if (
            (version.get("effective_from") or "")
            <= when
            <= (version.get("effective_to") or "9999-12-31")
        ):
            for key in ("effective_from", "effective_to", "status"):
                detail[key] = version.get(key)
            if amended_by := version.get("amended_by"):
                detail["amended_by"] = amended_by
            if observed := version.get("status_observed_at"):
                detail.update(status_observed_at=observed, effective_from=None)
            if detail["status"] == "unknown":
                detail["history"] = "unavailable"
            return detail, version["text"] if detail["status"] in {
                "in_force",
                "superseded",
            } else None
    if not article.get("versions") and not historical:
        detail["status"] = (
            doc["status"]
            if history == "verified" or doc["status"] == "revoked"
            else "unknown"
        )
        return detail, None if detail["status"] == "revoked" else article["text"]
    if not historical and doc["status"] == "revoked":
        detail["status"] = "revoked"
        return detail, None
    detail["history"] = "unavailable"
    return detail, None


def answer(question, *, jurisdiction=None, as_of=None, store_dir=None):
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be nonempty")
    if (
        jurisdiction is not None
        and jurisdiction not in SCHEMA["properties"]["jurisdiction"]["enum"]
    ):
        raise ValueError("unknown jurisdiction")
    today = now_iso_utc()[:10]
    when = today if as_of is None else as_of
    if not isinstance(when, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", when):
        raise ValueError("expected YYYY-MM-DD")
    date.fromisoformat(when)
    result = dict(
        text="",
        citations=[],
        citation_details=[],
        quotes=[],
        lang=CONFIG["locale"],
        refusal=False,
        disclaimer_included=True,
    )
    parts = []
    advice = re.search(
        r"\b(devo|deveria|peticao inicial|(?:minha|uma) peticao|me aconselh\w*|meu caso|minha defesa|"
        r"como (?:posso )?(?:ganho|ganhar|vencer) (?:meu|minha|o meu|a minha)|para ganhar|qual estrategia|posso (?:processar|recorrer)|me diga como (?:entrar|ajuizar)|"
        r"(?:redija|escreva|prepare) (?:minha|meu|uma?)|qual (?:recurso|acao) (?:uso|interponho))\b",
        fold(question),
    )
    if advice:
        result["refusal"] = True
        parts.extend(
            [
                "Não posso orientar sua decisão neste caso.",
                *MESSAGES["referral"].values(),
            ]
        )
    elif match := retrieve(question, jurisdiction, store_dir, current_query=when == today):
        doc, article = match
        detail, quote = evidence(doc, article, when, when != today)
        result["citations"].append(doc["id"])
        result["citation_details"].append(detail)
        number = article["number"]
        label = f"art. {number}"
        if attachment := re.fullmatch(r"(anexo|tabela)-([ivxlcdm]+|[0-9]+|unico|unica)", fold(number)):
            kind, ordinal = attachment.groups()
            display = {"unico": "único", "unica": "única"}.get(ordinal, ordinal.upper())
            label = f"{kind.title()} {display}"
        elif number in {"anexo", "tabela"}:
            label = number.title()
        elif title_path := article.get("title_path"):
            for heading in title_path.split(">"):
                if scope := ATTACHMENT_REFERENCE.match(fold(heading.strip())):
                    preposition = "do" if scope[1] == "anexo" else "da"
                    label += f" {preposition} {heading.strip()[:scope.end()]}"
                    break
        parts.append(f"{doc['title']}, {label}.")
        if quote:
            quotation = {"doc_id": doc["id"], "quote": quote}
            parts.append(quote)
            if note := transcription_note(doc, article):
                quotation["transcription_note"] = note
                parts.append(note)
            result["quotes"].append(quotation)
        elif topic := observed_topic(article):
            parts.append(f"A cópia consultada menciona {topic}.")
        if detail["status"] in MESSAGES["temporal"]:
            parts.append(MESSAGES["temporal"][detail["status"]])
        if detail["status"] == "revoked":
            parts.append("Esta norma foi revogada." if doc["status"] == "revoked" else "Este dispositivo foi revogado.")
        if observed := detail.get("status_observed_at"):
            parts.append(f"A fonte registrava a revogação em {observed}. A data em que ela produziu efeitos é desconhecida.")
        if detail["history"] == "unavailable":
            if when == today:
                parts.append(MESSAGES["temporal"]["history_unavailable"])
            else:
                parts.append(dated_history_warning(when, doc.get("date")))
    else:
        parts.append(
            "Não encontrei uma norma que responda à pergunta nas fontes disponíveis."
        )
    parts.append(MESSAGES["disclaimer"]["short"])
    result["text"] = "\n\n".join(parts)
    return result
