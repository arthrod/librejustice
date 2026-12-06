"""Prepare the offline São Paulo Q2 lawyer packet from a frozen S1 inventory."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory


def write_checksums(output: Path):
    lines = []
    for path in sorted(output.rglob("*")):
        if path.is_file() and path != output / "SHA256SUMS":
            with path.open("rb") as stream:
                checksum = hashlib.file_digest(stream, "sha256").hexdigest()
            lines.append(f"{checksum}  {path.relative_to(output)}\n")
    (output / "SHA256SUMS").write_text("".join(lines), encoding="utf-8")


def generate(inventory: Path, candidate: Path, archive: Path, output: Path, *, commit: str | None = None):
    if output.exists():
        raise FileExistsError(f"O diretório de destino já existe: {output}")

    from overlay.release.gate import packet as gate_packet
    from overlay.release.q2_gate_link import write_gate_link
    from overlay.release.q2_inputs import load_inputs
    from overlay.release.q2_render import write_review

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".q2-sp-") as staging:
        packet = Path(staging) / "pacote"
        packet.mkdir()
        frozen = packet / "inventario-s1"
        frozen.mkdir()
        for name in ("normas.xml.gz", "summary.json"):
            shutil.copyfile(inventory / name, frozen / name)
        formal = gate_packet(candidate, commit) if commit is not None else None
        binding, acts = load_inputs(frozen, candidate, packet, archive, formal=formal)
        if formal is not None:
            (packet / "sorteio-publicacao.json").write_text(
                json.dumps(formal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        binding["snapshot"] = candidate.parent.name
        write_gate_link(packet, corpus_sha256=binding["corpus_sha256"],
                        inventory_sha256=binding["inventory_sha256"],
                        sampled_ids=[act["id_norma"] for act in acts],
                        candidate_commit=commit)
        write_review(packet, binding, acts)
        rows = [act["candidate"] for act in acts if act["candidate"] is not None]
        receipt = dict(binding, pendentes=len(acts),
                       linhas_candidatas_localizadas=len(rows),
                       linhas_candidatas_ausentes=len(acts) - len(rows),
                       textos_integrais_declarados=sum(r.get("availability") == "full_text" for r in rows),
                       somente_metadados=sum(r.get("availability") == "metadata_only" for r in rows),
                       datas_de_publicacao_ausentes_no_candidato=sum(not r.get("publication_date") for r in rows),
                       atos_com_lacunas=sum(bool(act["unresolved"]) for act in acts),
                       decisao="pendente", inventario=str(inventory.resolve()),
                       candidato=str(candidate.resolve()), arquivo_de_fontes=str(archive.resolve()))
        (packet / "recibo.json").write_text(
            json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write_checksums(packet)
        packet.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, required=True, help="Frozen S1 directory")
    parser.add_argument("--candidate", type=Path, required=True, help="Snapshot sp_estadual.jsonl")
    parser.add_argument("--archive", type=Path, required=True, help="ALESP capture archive")
    parser.add_argument("--output", type=Path, required=True, help="New local directory")
    parser.add_argument("--commit", help="Full candidate commit for the publication-gate sample")
    args = parser.parse_args()
    generate(args.inventory, args.candidate, args.archive, args.output, commit=args.commit)
