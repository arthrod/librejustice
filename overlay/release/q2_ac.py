"""Build the Acre lawyer-review packet from the frozen draw and local acquisition."""
import argparse
import csv
import hashlib
import html
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from overlay.ingest.parsers.sapl.ac_queue import draw
from overlay.release.q2_render import STATUS, value


def build(archive, output, candidate=None):
    _, binding = draw("ac")
    report = json.loads((archive / "progress.json").read_bytes())
    if any(report[key] != value for key, value in binding.items()):
        raise ValueError("Acre review draw differs from the verified inventory")
    if [row["id"] for row in report["q2"]] != binding["ids"]:
        raise ValueError("review rows differ from the frozen draw")

    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as scratch:
        stage = Path(scratch) / "packet"
        stage.mkdir()
        write_packet(archive, stage, report, binding, candidate)
        stage.rename(output)


def write_packet(archive, output, report, binding, candidate=None):
    documents = {}
    if candidate is not None:
        data = candidate.read_bytes()
        sample = set(binding["ids"])
        for line in data.splitlines():
            doc = json.loads(line)
            uid = doc["publisher_record"]["id"]
            if uid in sample:
                if uid in documents or doc["id"] != f"urn:jl:ac_estadual:sapl:{uid}":
                    raise ValueError(f"invalid candidate identity for SAPL {uid}")
                documents[uid] = doc
        if documents.keys() != sample:
            raise ValueError("candidate lacks sampled Acre records")
        (output / "corpus.sha256").write_text(hashlib.sha256(data).hexdigest() + "\n")

    originals = output / "originais"
    originals.mkdir()
    sections = []
    for row in report["q2"]:
        uid = row["id"]
        receipt = json.loads((archive / "receipts" / f"{uid}.json").read_bytes())
        digest = row["sha256"]
        body = (archive / "blobs" / digest).read_bytes()
        if (hashlib.sha256(body).hexdigest() != digest or receipt["sha256"] != digest
                or receipt["id"] != uid or receipt["url"] != row["source_url"].replace("http://", "https://", 1)):
            raise ValueError(f"unverified capture for SAPL {uid}")
        if row["kind"] not in {"pdf", "doc", "docx", "rtf"}:
            raise ValueError(f"unsupported original for SAPL {uid}")
        name = f"{uid}.{row['kind']}"
        (originals / name).write_bytes(body)
        title = html.escape(row["title"])
        availability = {"full_text": "texto integral", "metadata_only": "somente metadados"}[row["bucket"]]
        comparison = ""
        if candidate is not None:
            doc = documents[uid]
            if doc["record_url"] != row["record_url"] or doc["inventory_page"]["sha256"] != row["page_sha256"]:
                raise ValueError(f"candidate catalogue provenance differs for SAPL {uid}")
            if doc["availability"] == "full_text":
                if doc["capture"]["sha256"] != digest or not doc["text"].strip():
                    raise ValueError(f"candidate original differs for SAPL {uid}")
                comparison = (f'<details><summary>Texto integral no corpus</summary>'
                              f'<pre>{html.escape(doc["text"])}</pre></details>')
            elif doc["availability"] == "metadata_only":
                comparison = "<p>O corpus contém somente os metadados deste ato.</p>"
            else:
                raise ValueError(f"unexpected candidate availability for SAPL {uid}")
            date_source = {"publisher_record": "cadastro da Assembleia", "original_text": "texto original",
                           "unavailable": "sem informação"}[doc["date_source"]]
            comparison += (
                f'<dl><dt>Vigência no corpus</dt><dd>{value(STATUS[doc["status"]])}</dd>'
                f'<dt>Data do ato</dt><dd>{value(doc.get("date"))} ({date_source})</dd>'
                f'<dt>Data de publicação</dt><dd>{value(doc.get("publication_date"))}</dd></dl>'
            )
        sections.append(f'<li><strong>{title}</strong><p>Extração: {availability}. '
                        f'<a href="originais/{name}">Original capturado</a> · '
                        f'<a href="{html.escape(row["record_url"], quote=True)}">Registro SAPL {uid}</a></p>{comparison}</li>')

    (output / "sorteio.json").write_text(json.dumps(binding, indent=2) + "\n")
    (output / "caderno.html").write_text(
        '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Revisão jurídica do Acre</title>'
        '<h1>Revisão jurídica do Acre</h1><p>Confira a redação, a vigência e as datas dos vinte atos '
        'nos originais e nas fontes oficiais. A classificação da extração é automática. '
        'Registre suas conclusões na <a href="respostas.csv">planilha de respostas</a>.</p><ol>'
        + '\n'.join(sections) + '</ol></html>', encoding="utf-8")
    with (output / "respostas.csv").open("x", newline="", encoding="utf-8") as stream:
        sheet = csv.writer(stream)
        sheet.writerow(["ID SAPL", "Ato", "Texto verificado", "Situação verificada", "Datas verificadas",
                        "Fonte consultada", "Observações", "Revisor", "Data da revisão"])
        for row in report["q2"]:
            sheet.writerow([row["id"], row["title"], *[""] * 7])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--candidate", type=Path, help="normalized Acre JSONL store")
    args = parser.parse_args()
    build(args.archive, args.output, args.candidate)
