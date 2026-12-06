"""Load frozen ALESP inventory, source captures and exact rows for Q2."""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

from overlay.ci.full_content import content_gap
from overlay.ingest.parsers.sp_estadual.alesp import DEFAULT_ID_TIPO_MAP
from overlay.ingest.parsers.sp_estadual.assets import asset_path
from overlay.ingest.parsers.sp_estadual.freeze import classify_tier

SAMPLE_SIZE = 60
OFFICIAL_FIELDS = ("idTipo", "numero", "data", "dataDO", "cadDO", "pagDO",
                   "situacao", "urlFicha", "ementa", "complemento")
GAPS = {
    "metadata_only": "O candidato contém apenas metadados ou não declara texto integral.",
    "empty_text": "Falta o texto do ato no candidato.",
    "missing_text_capture": "Falta uma captura identificada como fonte do texto.",
    "missing_provenance": "Falta o SHA-256 da captura ou a URL da fonte no candidato.",
}


def official_inventory(directory: Path):
    summary = json.loads((directory / "summary.json").read_bytes())
    official = {}
    seen = set()
    with gzip.open(directory / "normas.xml.gz", "rb") as xml:
        sha = hashlib.file_digest(xml, "sha256").hexdigest()
        if sha != summary["sha256"]:
            raise ValueError("SHA-256 do XML diverge do resumo S1")
        xml.seek(0)
        for _, node in ET.iterparse(xml):
            if node.tag != "norma":
                continue
            uid = (node.findtext("idNorma") or "").strip()
            if not re.fullmatch(r"[0-9]+", uid) or uid in seen:
                raise ValueError(f"idNorma inválido ou duplicado: {uid!r}")
            seen.add(uid)
            kind = (node.findtext("idTipo") or "").strip()
            if classify_tier(kind, node.findtext("numero")) == "A":
                fields = {name: (node.findtext(name) or "").strip() for name in OFFICIAL_FIELDS}
                official[uid] = dict(fields, doc_type=DEFAULT_ID_TIPO_MAP[kind])
            node.clear()
    if len(seen) != summary["inventory_count"] or len(official) != summary["tiers"]["A"]:
        raise ValueError("Contagem do XML diverge do resumo S1")
    if len(official) < SAMPLE_SIZE:
        raise ValueError("O inventário oficial contém menos de 60 atos de nível A")

    return dict(inventory_sha256=sha, inventory_count=len(seen), tier_a_count=len(official),
                source_url=summary["source_url"], sample_size=SAMPLE_SIZE), official


def official_draw(directory: Path):
    binding, official = official_inventory(directory)
    sha = binding["inventory_sha256"]

    def rank(uid):
        return hashlib.sha256(f"Q2-SP-v1/{sha}/{uid}".encode("ascii")).digest(), uid

    binding["sampling_method"] = (
        "Primeiros 60 idNorma do nível A em ordem crescente do SHA-256 "
        "dos bytes ASCII de Q2-SP-v1/{sha256_xml}/{idNorma}. "
        "Desempate por idNorma em ordem lexicográfica."
    )
    return binding, {uid: official[uid] for uid in sorted(official, key=rank)[:SAMPLE_SIZE]}


def capture_copy(capture, archive, output, unresolved, *, label, inventory, xml_sha, attachment=False):
    sha = capture.get("sha256", "")
    if not re.fullmatch("[a-f0-9]{64}", str(sha)):
        unresolved.append(f"{label} sem SHA-256 válido.")
        return None
    if sha == xml_sha:
        relative = Path("inventario-s1/normas.xml.gz")
        if not (output / relative).exists():
            (output / relative).parent.mkdir(exist_ok=True)
            shutil.copyfile(inventory / "normas.xml.gz", output / relative)
        return str(relative)
    path = Path("blobs") / sha[:2] / (sha + ".gz")
    if attachment and capture.get("url"):
        path = asset_path(capture["url"])
    source = archive / path if archive else None
    if source is None or not source.is_file():
        unresolved.append(f"{label} sem bytes disponíveis no arquivo local.")
        return None
    try:
        with gzip.open(source, "rb") as stream:
            raw = stream.read()
    except (OSError, EOFError):
        unresolved.append(f"{label} com arquivo local ilegível.")
        return None
    if hashlib.sha256(raw).hexdigest() != sha:
        unresolved.append(f"{label} com SHA-256 local divergente do candidato.")
        return None
    # Preserve the capture verbatim as evidence without opening active HTML inline.
    suffix = {"image/jpeg": ".jpg", "image/png": ".png", "application/pdf": ".pdf"}.get(
        capture.get("media_type"), ".bin")
    name = f"fontes/{sha}{suffix}"
    (output / name).write_bytes(raw)
    return name


def load_inputs(inventory_dir: Path, candidate: Path, output_dir: Path, archive: Path | None = None,
                *, formal=None):
    """Return binding and ordered review records, storing exact evidence below output_dir."""
    if formal is None:
        binding, official = official_draw(inventory_dir)
    else:
        binding, official = official_inventory(inventory_dir)
        if formal["inventory_count"] != binding["tier_a_count"]:
            raise ValueError("A contagem do universo de publicação diverge do inventário oficial S1")
        binding["sampling_method"] = "Amostra formal do validador de publicação para o candidato e o commit informados."
        binding["candidate_commit"] = formal["commit"]
    formal_lines = {} if formal is None else {act["line"]: act for act in formal["acts"]}
    selected = {}
    corpus = hashlib.sha256()
    matches = {}
    with candidate.open("rb") as stream:
        for number, raw in enumerate(stream, 1):
            corpus.update(raw)
            row = json.loads(raw)
            if row.get("source_id") != "sp_estadual" or row.get("jurisdiction") != "br.sp.estadual":
                raise ValueError(f"Fonte ou jurisdição incompatível na linha {number}")
            uid = str(row.get("id_norma", ""))
            if formal is not None:
                if number not in formal_lines:
                    continue
                expected = formal_lines[number]
                if (uid not in official or row["id"] != expected["id"]
                        or official[uid]["doc_type"] != row["doc_type"]
                        or hashlib.sha256(raw).hexdigest() != expected["row_sha256"]):
                    raise ValueError("Linha do sorteio formal incompatível com o candidato ou com o S1")
                selected[number] = uid
            if uid in official:
                if uid in matches:
                    raise ValueError(f"idNorma duplicado no candidato: {uid}")
                matches[uid] = number, raw, row
    if formal is not None:
        if (corpus.hexdigest() != formal["corpus_sha256"]
                or len(selected) != SAMPLE_SIZE or len(set(selected.values())) != SAMPLE_SIZE):
            raise ValueError("O sorteio formal não corresponde aos bytes do candidato")
        official = {selected[act["line"]]: official[selected[act["line"]]] for act in formal["acts"]}
    (output_dir / "candidatos").mkdir()
    (output_dir / "fontes").mkdir()
    acts = []
    for uid, metadata in official.items():
        unresolved = []
        item = dict(id_norma=uid, official=metadata, candidate=None, line=None,
                    row_sha256=None, row_file=None, capture_file=None, body_capture_file=None,
                    status_capture_file=None, attachment_files=[], unresolved=unresolved)
        if uid in matches:
            number, raw, row = matches[uid]
            name = f"candidatos/{uid}.jsonl"
            (output_dir / name).write_bytes(raw)
            item.update(candidate=row, line=number, row_file=name, row_sha256=hashlib.sha256(raw).hexdigest())
            if row.get("doc_type") != metadata["doc_type"]:
                unresolved.append("A espécie normativa do candidato diverge da espécie no S1.")
            gap = content_gap(row)
            if gap:
                unresolved.append(GAPS[gap])
            captures = [("capture_file", "Captura principal", row.get("capture") or {})]
            if body := row.get("official_body_capture"):
                captures.append(("body_capture_file", "Captura do corpo oficial", body))
            if status := (row.get("status_evidence") or {}).get("capture"):
                captures.append(("status_capture_file", "Captura da situação", status))
            for field, label, capture in captures:
                item[field] = capture_copy(capture, archive, output_dir, unresolved, label=label,
                                          inventory=inventory_dir, xml_sha=binding["inventory_sha256"])
            for index, attachment in enumerate(row.get("attachment_captures") or [], 1):
                label = f"Anexo {index}"
                local = capture_copy(attachment, archive, output_dir, unresolved, label=label,
                                     inventory=inventory_dir, xml_sha=binding["inventory_sha256"],
                                     attachment=True)
                item["attachment_files"].append(local)
                if attachment.get("status") != "transcribed":
                    unresolved.append(f"{label} sem transcrição verificada no candidato.")
        else:
            unresolved.append("Nenhuma linha candidata localizada para este idNorma oficial.")
        acts.append(item)
    return dict(binding, corpus_sha256=corpus.hexdigest()), acts
