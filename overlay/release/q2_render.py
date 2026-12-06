"""Render the locally bound São Paulo evidence and a separate pending worksheet."""
import re
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from overlay.ingest.parsers.sp_estadual.alesp import SITUATIONS
from overlay.ingest.parsers.statutory_articles import ALESP

KINDS = {"lei": "Lei", "lei.complementar": "Lei complementar", "constituicao": "Constituição",
         "emenda.constitucional": "Emenda constitucional"}
STATUS = {"unknown": "Vigência não verificada", "in_force": "Em vigor", "revoked": "Revogada"}
AVAILABILITY = {"full_text": "Texto integral declarado", "metadata_only": "Somente metadados"}
ABSENT = "Sem informação"
SINGLE_ARTICLE = re.compile(r"^\s*(?:Art(?:igo)?\.?)\s+[ÚU]nico\b", re.IGNORECASE)


def value(raw):
    return escape(str(raw)) if raw is not None and raw != "" else ABSENT


def link(url, label):
    if url and urlsplit(url).scheme in {"https", "http"} and urlsplit(url).hostname:
        return f'<a href="{escape(url, quote=True)}">{label}</a>'
    return f"{label} indisponível"


def article_excerpt(candidate):
    if not candidate or candidate.get("availability") != "full_text":
        return None
    for article in candidate.get("articles") or []:
        text = article.get("text")
        if text and text.strip():
            return text
    lines = []
    for line in (candidate.get("text") or "").splitlines():
        if ALESP.match_article_start(line) or SINGLE_ARTICLE.match(line):
            if lines:
                break
            lines.append(line)
        elif lines:
            lines.append(line)
    return "\n".join(lines).rstrip() or None


def situation(code):
    if not code:
        return ABSENT
    return f"{value(code)} · {escape(SITUATIONS.get(str(code), 'Descrição indisponível'))}"


def act_sheet(index, act):
    official = act["official"]
    uid = value(act["id_norma"])
    candidate = act["candidate"] or {}
    kind = value(KINDS.get(official["doc_type"], official["doc_type"]))
    number = str(official.get("numero") or "")
    complement = str(official.get("complemento") or "")
    title = f"{kind} nº {value(number + complement)}" if number else kind
    status = candidate.get("status")
    availability = candidate.get("availability")
    gazette = " · ".join(value(official[k]) for k in ("cadDO", "pagDO") if official.get(k))
    evidence = candidate.get("status_evidence") or {}
    observed = evidence.get("capture") or {}
    excerpt = article_excerpt(candidate)
    text_section = "<p>Pendente de conferência. Trecho de artigo indisponível no registro candidato.</p>"
    if excerpt:
        passage = escape(excerpt[:1800])
        note = "<p>O trecho continua no registro candidato.</p>" if len(excerpt) > 1800 else ""
        text_section = f"<blockquote>{passage}</blockquote>{note}"
    details = [
        ("Data do ato", value(official.get("data")), value(candidate.get("date"))),
        ("Publicação", value(official.get("dataDO")), value(candidate.get("publication_date"))),
        ("Início de vigência", "Sem campo correspondente", value(candidate.get("commencement_date"))),
        ("Situação ALESP", situation(official.get("situacao")), situation(candidate.get("source_situation"))),
    ]
    rows = "".join(f'<tr><th scope="row">{k}</th><td>{a}</td><td>{b}</td></tr>' for k, a, b in details)
    sources = [link(official.get("urlFicha"), "Ficha oficial da norma")]
    if candidate:
        sources.append(link(candidate.get("source_url"), "Fonte indicada pelo candidato"))
    if act.get("capture_file"):
        sources.append(f'<a href="{value(act["capture_file"])}" download>Baixar captura da fonte</a>')
    if act.get("row_file"):
        sources.append(f'<a href="{value(act["row_file"])}" download>Registro candidato integral (JSONL)</a>')
    body = candidate.get("official_body_capture") or {}
    if body:
        sources.append(link(body.get("url"), "Página oficial do texto"))
    if act.get("body_capture_file"):
        sources.append(f'<a href="{value(act["body_capture_file"])}" download>Baixar página capturada</a>')
    for i, attachment in enumerate(candidate.get("attachment_captures") or []):
        n = value(attachment.get("sequence", i + 1))
        sources.append(link(attachment.get("url"), f"Anexo {n} na ALESP"))
        files = act.get("attachment_files") or []
        if i < len(files) and files[i]:
            sources.append(f'<a href="{value(files[i])}" download>Baixar anexo {n}</a>')
    status_evidence = "O candidato não traz registro separado de evidência da situação."
    if evidence:
        status_evidence = (link(evidence.get("source_url"), "Fonte da situação")
                           + f' · Coleta {value(observed.get("retrieved_at"))} · SHA-256 '
                           + f'<code>{value(observed.get("sha256") or evidence.get("sha256"))}</code>')
        if act.get("status_capture_file"):
            status_evidence += f' · <a href="{value(act["status_capture_file"])}" download>Baixar evidência da situação</a>'
        if evidence.get("title"):
            status_evidence += f'<br>{value(evidence["title"])}'
    if status == "in_force" and official.get("situacao") == "1" and not evidence:
        status_evidence += (" <strong>Conferir vigência.</strong> O código 1 indica apenas ausência de "
                            "revogação expressa. Para confirmar a declaração de vigência do candidato, "
                            "verifique as alterações posteriores e registre o fundamento no formulário.")
    gaps = ""
    if act["unresolved"]:
        items = "".join(f"<li>{value(reason)}</li>" for reason in act["unresolved"])
        gaps = f'<aside><strong>Pendências documentais</strong><ul>{items}</ul></aside>'
    return f"""<article id="ato-{uid}">
<p class="eyebrow">Ficha {index:02} · ALESP {uid}</p><h2>{title}</h2>
<p>{value(official.get('ementa'))}</p><p>{' · '.join(sources)}</p>
<table><thead><tr><th>Conferência</th><th>Inventário oficial S1</th><th>Registro candidato</th></tr></thead>
<tbody>{rows}</tbody></table><p>Diário Oficial, caderno e página · {gazette or ABSENT}</p>
<h3>Vigência declarada pelo candidato</h3>
<p>{value(STATUS.get(status, status))} · Código registrado <code>{value(status)}</code></p>
<p>{status_evidence}</p>
<h3>Trecho de artigo no candidato</h3><p>{value(AVAILABILITY.get(availability, availability))}</p>
{text_section}{gaps}
<details><summary>Identificação dos bytes</summary><p>Identificador do candidato · <code>{value(candidate.get('id'))}</code>
<br>Linha {value(act.get('line'))} · SHA-256 <code>{value(act.get('row_sha256'))}</code>
<br>Coleta da fonte do candidato · {value((candidate.get('capture') or {}).get('retrieved_at'))}
<br>SHA-256 declarado da captura · <code>{value((candidate.get('capture') or {}).get('sha256'))}</code></p></details>
</article>"""


def write_review(out: Path, binding: dict, acts: list):
    digest = binding["corpus_sha256"]
    inventory = binding["inventory_sha256"]
    nav = " ".join(f'<a href="#ato-{value(act["id_norma"])}">{index:02}</a>'
                   for index, act in enumerate(acts, 1))
    sheets = "".join(act_sheet(index, act) for index, act in enumerate(acts, 1))
    count = len(acts)
    tier_count = f"{binding['tier_a_count']:,}".replace(",", ".")
    missing = sum(bool(act["unresolved"]) for act in acts)
    html = f"""<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Revisão Q2 · São Paulo</title>
<style>
*{{box-sizing:border-box}}body{{max-width:56rem;margin:auto;padding:1.5rem;color:#182d31;font:1rem/1.55 system-ui,sans-serif}}
h1,h2,h3{{line-height:1.2}}h1,h2,blockquote{{font-family:Georgia,serif}}a{{color:#124e6b}}
article{{border-top:2px solid #426468;margin-top:2rem;padding-top:.6rem}}h2{{margin-top:.3rem}}
.eyebrow{{color:#3b585e;margin-bottom:0}}table{{border-collapse:collapse;width:100%}}
th,td{{padding:.45rem;text-align:left;border-bottom:1px solid #d5ddda;vertical-align:top}}
code{{overflow-wrap:anywhere}}blockquote{{margin:1rem 0;padding:0 1rem;white-space:pre-wrap;border-left:3px solid #638278}}
aside{{padding:.7rem 1rem;background:#fff1d7}}nav a{{display:inline-block;padding:.2rem .35rem}}
@media print{{article{{break-before:page}}nav{{display:none}}body{{max-width:none;padding:0;font-size:10pt}}}}
</style><main><header><p class="eyebrow">Legislação estadual · São Paulo</p><h1>Caderno de revisão jurídica Q2</h1>
<p><strong>Revisão pendente.</strong> Confira o texto, as datas e a situação jurídica de cada ato.
Registre divergências e a fonte consultada no <a href="respostas-pendentes.md">formulário de resposta</a>.
A decisão formal de liberação segue o <a href="vinculo-q2.md">procedimento Q2</a>.</p>
<p>Foram sorteados {count} atos entre os {tier_count} da faixa A do inventário S1.
A seleção usou os identificadores oficiais da ALESP antes da consulta ao candidato.
Há {missing} fichas com pendências documentais.</p>
<p>Compare as duas colunas de datas e abra a ficha oficial para conferir a publicação e alterações.
O código 1 da ALESP informa ausência de revogação expressa. A conclusão sobre vigência cabe à pessoa revisora.</p>
<details><summary>Origem da amostra</summary><p>{link(binding.get('source_url'), 'Inventário XML da ALESP')}
 · SHA-256 <code>{value(inventory)}</code><br>Cópia candidata · {value(binding.get('snapshot'))}
<br>SHA-256 do arquivo JSONL · <code>{value(digest)}</code></p>
<p>{value(binding['sampling_method'])}</p><p><a href="inventario-s1/normas.xml.gz" download>Baixar XML oficial congelado</a>
 · <a href="recibo.json">Consultar recibo</a></p></details></header>
<nav aria-label="Ir para a ficha"><h2>Fichas</h2>{nav}</nav>{sheets}</main></html>"""
    (out / "caderno.html").write_text(html, encoding="utf-8")
    response_rows = "\n".join(f"| {act['id_norma']} | pendente | pendente | pendente | |" for act in acts)
    response = f"""# Formulário de resposta · Revisão Q2 de São Paulo

Decisão geral pendente. Preencha uma cópia deste formulário após consultar o [caderno de revisão](caderno.html).

Candidato (SHA-256): `{digest}`

Inventário oficial (SHA-256): `{inventory}`

Nome da pessoa revisora: ____________________

Inscrição na OAB (UF e número): ____________________

Data da revisão: ____________________

Para cada campo, registre **conferido**, **divergente** ou **inconclusivo**.
Mantenha **pendente** até a análise. Na última coluna, identifique o artigo,
a data ou a situação examinada, a fonte consultada e a correção ou diligência necessária.

| ID ALESP | Texto | Datas | Situação jurídica | Fonte, justificativa e observações |
| --- | --- | --- | --- | --- |
{response_rows}

## Parecer da pessoa revisora

Conclusão geral: pendente

Fundamentos e pendências: ____________________

Este formulário documenta a conferência humana. A autorização formal segue o [procedimento Q2](vinculo-q2.md).
"""
    (out / "respostas-pendentes.md").write_text(response, encoding="utf-8")
