"""Measure São Paulo text availability against the frozen publisher inventory."""
import argparse
from collections import Counter
from html import escape
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path

from overlay.ci.alesp_sample import inventory_rows
from overlay.ci.full_content import STATE_INVENTORY, content_gap


def reconcile(inventory, docs):
    unseen = set(inventory)
    totals = Counter(inventory.values())
    result = {tier: dict(inventory=n, full_text=0, metadata_only=0, failed=0, reasons=Counter())
              for tier, n in totals.items()}
    for doc in docs:
        key = str(doc.get("id_norma", ""))
        if key not in unseen:
            raise ValueError(f"Unknown or duplicate official ALESP identifier {key!r}")
        unseen.remove(key)
        row = result[inventory[key]]
        reason = content_gap(doc)
        if reason is None:
            row["full_text"] += 1
        elif reason == "metadata_only":
            row["metadata_only"] += 1
            row["reasons"][doc.get("acquisition_status") or "unspecified"] += 1
        else:
            row["failed"] += 1
            row["reasons"][reason] += 1
    for key in unseen:
        row = result[inventory[key]]
        row["failed"] += 1
        row["reasons"]["missing_publisher_act"] += 1
    return result


def public_report(store, inventory_dir=STATE_INVENTORY):
    summary, rows = inventory_rows(inventory_dir)
    inventory = {key: tier for key, tier, _, _ in rows}
    if len(inventory) != summary["inventory_count"]:
        raise ValueError("Publisher count mismatch")
    checksum = hashlib.sha256()
    with store.open("rb") as stream:
        stat = os.fstat(stream.fileno())
        def records():
            for line in stream:
                checksum.update(line)
                yield json.loads(line)
        tiers = reconcile(inventory, records())
        if os.fstat(stream.fileno()).st_ctime_ns != stat.st_ctime_ns:
            raise ValueError("State snapshot changed during reconciliation")
    return dict(inventory_sha256=summary["sha256"], store_sha256=checksum.hexdigest(),
                updated_at=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(), tiers=tiers)


REASON_LABELS = {
    "archival_register_only": "apenas registro arquivístico",
    "empty_text": "texto vazio",
    "gazette_page_candidates": "páginas do diário a conferir",
    "gazette_page_only": "apenas página do diário oficial",
    "gazette_temporary_server_error": "diário oficial temporariamente indisponível",
    "html_heading_conflicts_with_inventory": "título divergente do inventário",
    "html_identity_or_completeness_unverified": "identidade ou integridade do texto a conferir",
    "linked_content_requires_extraction": "documento vinculado aguarda extração",
    "linked_document_scope_unverified": "abrangência do documento vinculado a conferir",
    "missing_provenance": "origem do texto a conferir",
    "missing_publisher_act": "ato ausente do arquivo servido",
    "missing_text_capture": "captura do texto ausente",
    "nonarticle_body_unverified": "conteúdo sem artigos a conferir",
    "pdf_awaiting_transcription": "PDF aguarda transcrição",
    "pdf_identity_unverified": "identidade do PDF a conferir",
    "unspecified": "motivo não informado",
}


PENDING = "<p>Níveis A, B e C — cobertura pendente.</p>"


def sp_coverage_html(unit, report):
    if report is None:
        return PENDING
    rows = []
    for tier, data in sorted(report["tiers"].items()):
        missing = data["metadata_only"] + data["failed"]
        reasons = ", ".join(f"{escape(REASON_LABELS.get(reason, reason))} ({count})"
                            for reason, count in sorted(data["reasons"].items()))
        rows.append(f'<tr><th scope="row">{escape(tier)}</th>'
                    f'<td>{data["inventory"]}</td><td>{data["full_text"]}</td><td>{missing}</td>'
                    f'<td>{reasons or "—"}</td></tr>')
    url = escape(unit["enumeration"], quote=True)
    return (f'<p><a class="underline" href="{url}">Inventário oficial da ALESP</a></p>'
            '<p>A: Constituição, emendas e leis. B: decretos numerados e decretos-leis. '
            'C: demais atos.</p>'
            '<div class="overflow-x-auto"><table><caption>Atos por nível</caption><thead><tr>'
            '<th>Nível</th><th>Listados</th><th>Com texto</th><th>Sem texto</th>'
            '<th>Motivos</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>'
            f'<p>Última atualização do arquivo: {escape(report["updated_at"])}</p>'
            f'<details><summary>Identificação dos dados (SHA-256)</summary>'
            f'<p class="break-all">Inventário: {escape(report["inventory_sha256"])}</p>'
            f'<p class="break-all">Arquivo servido: {escape(report["store_sha256"])}</p></details>')


def coverage_html(report, *, sp_only=False):
    registry = Path(__file__).resolve().parents[1] / "manifests/state-sources.json"
    units = json.loads(registry.read_text())
    if sp_only:
        return sp_coverage_html(next(unit for unit in units if unit["uf"] == "SP"), report)
    sections = []
    for unit in units:
        uf = escape(unit["uf"])
        publisher = escape(unit["publisher"])
        body = sp_coverage_html(unit, report) if uf == "SP" else PENDING
        sections.append(f'<section id="uf-{uf}" class="mt-6"><h2 class="font-semibold">'
                        f'{uf} · {publisher}</h2>{body}</section>')
    return "".join(sections)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path, nargs="?")
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--html", action="store_true")
    formats.add_argument("--sp-html", action="store_true", help="render only the mounted São Paulo coverage fragment")
    args = parser.parse_args()
    if args.html or args.sp_html:
        report = public_report(args.store) if args.store is not None else None
        print(coverage_html(report, sp_only=args.sp_html))
    elif args.store is None:
        parser.error("a serving JSONL file is required")
    else:
        print(json.dumps(public_report(args.store), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
