"""Draw candidates from captured Paraná ordinary-law annual list pages."""
import hashlib
import json
from pathlib import Path

import yaml

from overlay.ingest.core.runner import REPO_ROOT
from overlay.ingest.parsers.pr_estadual.catalog import law_identity, read_annual_catalog


def read_freeze(root: Path, ledger_sha256=None):
    manifest = yaml.safe_load((REPO_ROOT / "overlay/manifests/pr_estadual.yaml").read_bytes())
    query = manifest["index_count_query"]
    ledger_bytes = (root / Path(query["receipt_path"]).name).read_bytes()
    digest = hashlib.sha256(ledger_bytes).hexdigest()
    if digest != (ledger_sha256 or query["receipt_sha256"]):
        raise ValueError("Paraná annual receipt ledger digest mismatch")
    ledger = json.loads(ledger_bytes)
    for year, page in ledger["years"].items():
        url = ("https://www.legislacao.pr.gov.br/legislacao/listarAtosAno.do"
               f"?action=listarAtos&anoAto={year}&isPaginado=false")
        form = page["form"]
        if (len(year) != 4 or not year.isascii() or not year.isdigit() or page["url"] != url
                or any(form.get(k) != "1" for k in ("codTipoAto", "codTipoAtoSelecionado"))
                or any(form.get(k) != "1100" for k in ("codOrgaoUnidade", "codOrgaoUnidadeSelecionado"))
                or form.get("isPaginado") != "false"):
            raise ValueError("unexpected Paraná publisher request or catalogue scope")
    archive = root / Path(query["casa_civil_archive"]).name
    records, conflicts = read_annual_catalog(archive, ledger)
    return ledger, digest, records, conflicts


def load(root: Path, *, ledger_sha256=None):
    ledger, digest, records, conflicts = read_freeze(root, ledger_sha256)
    counts = {year: page["count"] for year, page in ledger["years"].items()}
    if sum(counts.values()) != ledger["count"]:
        raise ValueError("Paraná annual listing total disagrees with receipt ledger")
    years = set(map(int, counts))
    rows = []
    undated = []
    for aid, (row, _) in sorted(records.items()):
        decade = 0
        if aid not in conflicts:
            try:
                date, _ = law_identity(row["title"])
                decade = date.year // 10 * 10
            except ValueError:
                undated.append(aid)
        rows.append((f"pr_estadual:{aid}", "A", decade, "lei"))
    return {
        "scope": ledger["scope"], "complete": False, "inventory_count": len(rows),
        "counts_by_listing_year": counts, "ledger_sha256": digest,
        "absent_years_between_captures": sorted(set(range(min(years), max(years) + 1)) - years),
        "conflicting_ids": sorted(conflicts), "unrecognized_headings": undated,
    }, rows
