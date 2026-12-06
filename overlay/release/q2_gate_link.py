"""Link independently sampled ALESP evidence to the existing Q2 review process."""
import json
import re
from collections.abc import Sequence
from pathlib import Path


# The reviewed production profile introduced both the validator and the staging rules here.
GATE_SOURCE = "https://github.com/arthrod/librejustice/blob/f535b2fd752ac9f3a02ed67820a78059ce9b8cb3/overlay"


def write_gate_link(out_dir: Path, *, corpus_sha256: str, inventory_sha256: str,
                    sampled_ids: Sequence[str], candidate_commit: str | None = None) -> None:
    ids = list(sampled_ids)
    if len(ids) != 60 or len(set(ids)) != 60:
        raise ValueError("Q2 requires 60 distinct official São Paulo act IDs")
    if any(not re.fullmatch(r"[0-9a-f]{64}", value)
           for value in (corpus_sha256, inventory_sha256)):
        raise ValueError("invalid Q2 input SHA-256")
    binding = {
        "purpose": "independent_official_sample",
        "source": "sp_estadual",
        "decision": "pending",
        "corpus_sha256": corpus_sha256,
        "official_inventory_sha256": inventory_sha256,
        "official_sample_ids": ids,
    }
    sampling = (
        "O sorteio deste caderno parte do inventário oficial S1. O validador de publicação "
        "`overlay.release.gate` faz seu próprio sorteio. Uma resposta sobre um ato deste caderno "
        "só serve como evidência para o mesmo ato e a mesma versão."
    )
    if candidate_commit is not None:
        if not re.fullmatch(r"[0-9a-f]{40}", candidate_commit):
            raise ValueError("invalid Q2 candidate commit")
        binding.update(purpose="publication_gate_sample", candidate_commit=candidate_commit)
        sampling = (
            f"O caderno segue a ordem do [sorteio formal](sorteio-publicacao.json) para o commit "
            f"`{candidate_commit}`. O validador `overlay.release.gate` recompõe a amostra "
            "com os bytes do candidato e esse commit."
        )
    (out_dir / "vinculo-q2.json").write_text(
        json.dumps(binding, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "vinculo-q2.md").write_text(f"""# Encaminhamento para a revisão Q2

**São Paulo estadual · Revisão jurídica pendente**

A etapa Q2 do Plano 2 exige a conferência do texto, das datas e da situação de vigência
de 60 atos estaduais da faixa A. Para liberar São Paulo, a revisão deve encontrar zero
erros de vigência. Registre as divergências e as lacunas no formulário deste caderno.
Uma lacuna mantém o item pendente.

## Identificação das evidências

O [registro do sorteio](vinculo-q2.json) identifica os 60 atos pelo código da ALESP,
na ordem das fichas. O SHA-256 do arquivo candidato `sp_estadual.jsonl` é
`{corpus_sha256}`. O SHA-256 de referência do inventário oficial é
`{inventory_sha256}`.

## Como a decisão chega à publicação

{sampling}

Para registrar a decisão formal, o responsável pelo controle de publicação gera o pacote
Q2 com o commit completo do candidato. A pessoa revisora registra no arquivo controlado
`sp_estadual.review.json` a decisão, o nome, a inscrição na OAB, a data e o resultado
de cada verificação de texto, datas e situação. Na publicação, o sistema recompõe o
pacote a partir dos bytes do candidato e valida a decisão. A aprovação prévia da revisão
das respostas também é exigida. O formulário deste caderno serve para encaminhar a
análise humana. A autorização de publicação permanece no fluxo de revisão controlado.

[Validação da revisão por fonte]({GATE_SOURCE}/release/gate.py) ·
[Conferência na preparação da versão]({GATE_SOURCE}/release/production.py) ·
[Condições da revisão das respostas]({GATE_SOURCE}/eval/RELEASE_GATE.md)
""", encoding="utf-8")
