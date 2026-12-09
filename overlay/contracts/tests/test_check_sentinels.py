from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import yaml

SCRIPT_PATH = Path(__file__).resolve().parent / "check_sentinels.py"

FEDERAL_IDS = [
    "urn:lex:br:federal:constituicao:1988-10-05;1988",
    "urn:lex:br:federal:lei:1990-09-11;8078",
]
FEDERAL_FILLER_ID = "urn:lex:br:federal:lei:1999-09-09;999"
FEDERAL_FILLER_ID_2 = "urn:lex:br:federal:lei:2000-01-01;888"
ESTADUAL_IDS = [
    "urn:lex:br;sao.paulo:estadual:constituicao:1989-10-05;seq-alesp-155101",
    "urn:lex:br;sao.paulo:estadual:lei:1988-02-02;1111",
    "urn:lex:br;sao.paulo:estadual:lei:1988-03-03;2222",
]
MUNICIPAL_IDS = [
    "urn:jl:sp_municipal:lei_organica:1990-04-04;0",
    "urn:jl:sp_municipal:decreto:2001-01-01;500",
    "urn:jl:sp_municipal:portaria:2002-02-02;600",
]
CVM_IDS = [
    "urn:jl:cvm:resolucao:2022-07-13;160",
    "urn:jl:cvm:resolucao:2022-12-23;175",
    "urn:jl:cvm:instrucao:2003-03-03;700",
]

COVERAGE_TAGS = [
    "br.federal",
    "br.sp.estadual",
    "br.sp.municipal.sao_paulo",
    "br.federal.cvm",
]

RAW_SOURCES = ["federal", "sp_estadual", "sp_municipal", "cvm"]


def _entry(tag: str, doc_id: str) -> dict[str, str]:
    return {"jurisdiction": tag, "id": doc_id}


def _valid_entries() -> list[dict[str, str]]:
    return (
        [_entry("br.federal", doc_id) for doc_id in [*FEDERAL_IDS, FEDERAL_FILLER_ID]]
        + [_entry("br.sp.estadual", doc_id) for doc_id in ESTADUAL_IDS]
        + [_entry("br.sp.municipal.sao_paulo", doc_id) for doc_id in MUNICIPAL_IDS]
        + [_entry("br.federal.cvm", doc_id) for doc_id in CVM_IDS]
    )


def _load_check(monkeypatch, tmp_path: Path, entries: list[dict[str, str]]):
    spec = importlib.util.spec_from_file_location("check_sentinels_under_test", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    interfaces = tmp_path / "interfaces.md"
    interfaces.write_text(
        "# interfaces fixture\n"
        "- lexml_urn_regex: `^urn:lex:br([;:][a-z0-9._-]+)+:[0-9]{4}(-[0-9]{2}-[0-9]{2})?;[a-z0-9._-]+$`\n"
        "- synthetic_urn_regex: `^urn:jl:(?:[a-z0-9_]+:[a-z0-9._-]+:[0-9]{4}-[0-9]{2}-[0-9]{2};[a-zA-Z0-9._-]+|(?:ac|al|am|ro)_estadual:sapl:[1-9][0-9]*|rj_estadual:alerj:[a-f0-9]{32})$`\n",
        encoding="utf-8",
    )
    sentinels_file = tmp_path / "sentinels.yaml"
    sentinels_file.write_text(yaml.safe_dump({"sentinels": entries}), encoding="utf-8")
    raw_dir = tmp_path / "raw"
    for source in RAW_SOURCES:
        (raw_dir / source).mkdir(parents=True, exist_ok=True)
        (raw_dir / source / "sample.json").write_text(
            '{"url": "https://example.com", "fetched_at": "2026-01-01T00:00:00Z"}',
            encoding="utf-8",
        )

    monkeypatch.setattr(module, "SENTINELS_PATH", sentinels_file)
    monkeypatch.setattr(module, "INTERFACES_PATH", interfaces)
    monkeypatch.setattr(module, "RAW_DIR", raw_dir)
    # Later contract layers (dated lookups, coverage-tag renaming) are
    # orthogonal to these checks; neutralize them when present.
    if hasattr(module, "REQUIRED_COVERAGE_TAGS"):
        monkeypatch.setattr(module, "REQUIRED_COVERAGE_TAGS", list(COVERAGE_TAGS))
    if hasattr(module, "DATED_LOOKUPS_PATH"):
        dated = tmp_path / "dated_lookups.yaml"
        dated.write_text("cases: []\n", encoding="utf-8")
        monkeypatch.setattr(module, "DATED_LOOKUPS_PATH", dated)
        if hasattr(module, "REQUIRED_DATED_LOOKUP_IDS"):
            monkeypatch.setattr(module, "REQUIRED_DATED_LOOKUP_IDS", [])
    return module


def test_accepts_valid_sentinels(tmp_path: Path, monkeypatch, capsys) -> None:
    module = _load_check(monkeypatch, tmp_path, _valid_entries())
    assert module.main() == 0
    out = capsys.readouterr().out
    assert "PASS" in out


def test_duplicate_ids_do_not_satisfy_coverage(tmp_path: Path, monkeypatch, capsys) -> None:
    """A jurisdiction whose entries repeat one id must not reach the
    three-sentinel coverage minimum."""
    entries = _valid_entries()
    # federal now has three entries but only two distinct ids.
    entries[2] = entries[0]
    module = _load_check(monkeypatch, tmp_path, entries)
    assert module.main() != 0
    assert "br.federal" in capsys.readouterr().err


def test_required_sentinel_must_use_expected_jurisdiction(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A required id listed under the wrong jurisdiction must not satisfy the
    required-sentinel check."""
    entries = _valid_entries()
    # swap the correctly-tagged CF/1988 for a distinct filler so br.federal
    # keeps three distinct ids, then add the CF/1988 id under the wrong
    # jurisdiction; only the tag-bound required check can catch it
    entries[0] = _entry("br.federal", FEDERAL_FILLER_ID_2)
    entries.append(_entry("br.federal.cvm", FEDERAL_IDS[0]))
    module = _load_check(monkeypatch, tmp_path, entries)
    assert module.main() != 0
    assert "CF/1988" in capsys.readouterr().err
