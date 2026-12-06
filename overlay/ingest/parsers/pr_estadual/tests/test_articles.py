import pytest

import yaml
from overlay.ingest.core.runner import resolve_parser, run_ingest, REPO_ROOT


def test_frozen_parana_act(tmp_path):
    manifest_path = REPO_ROOT / "overlay/manifests/pr_estadual.yaml"
    manifest = yaml.safe_load(manifest_path.read_text())
    raw = REPO_ROOT / manifest["index_count_query"]["capture"]["path"]
    code, report = run_ingest(manifest_path=manifest_path, store_dir=tmp_path, raw_input=raw)
    assert code == 0, report
    parser = resolve_parser(manifest["parser"])
    doc, = parser.parse(raw, manifest)
    assert doc["id"].endswith(":lei:2024-07-18;22058")
    assert [a["number"] for a in doc["articles"]] == ["1", "2"]
    assert "Dia Estadual da Defesa Civil" in doc["articles"][0]["text"]
    assert "Esta Lei entra em vigor" in doc["articles"][1]["text"]
    assert doc["status"] == "unknown"
    assert doc["capture"]["sha256"].startswith("896d0fb8")
    with pytest.raises(ValueError, match="digest"):
        list(parser.parse(b"modified", manifest))


def test_separate_unlabeled_paragraph_stays_with_its_article():
    import gzip
    from overlay.ingest.parsers.pr_estadual.parser import extract
    data = gzip.open(REPO_ROOT / "overlay/fixtures/raw/pr_estadual/lei_22058_2024.html.gz").read()
    data = data.replace(b'<b class="labelAto">Art. 2', 'Parágrafo único. Condição operacional.</p><p><b class="labelAto">Art. 2'.encode(), 1)
    articles = extract(data)[3]
    assert "Condição operacional" in articles[0]["text"]
    assert "Palácio" not in articles[-1]["text"]
