"""Build the Acre lawyer-review packet from the frozen draw and local acquisition."""
import argparse
import csv
import hashlib
import html
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from overlay.ingest.parsers.sapl.ac_queue import draw


def build(archive, output):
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
        write_packet(archive, stage, report, binding)
        stage.rename(output)


def write_packet(archive, output, report, binding):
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
        sections.append(f'<li><strong>{title}</strong><p>Extração: {availability}. '
                        f'<a href="originais/{name}">Original capturado</a> · '
                        f'<a href="{html.escape(row["record_url"], quote=True)}">Registro SAPL {uid}</a></p></li>')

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
    args = parser.parse_args()
    build(args.archive, args.output)
