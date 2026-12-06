import yaml

from overlay.ingest.core.runner import REPO_ROOT, resolve_parser, run_ingest


def test_captured_alerj_law(tmp_path):
    path = REPO_ROOT / "overlay/manifests/rj_estadual.yaml"
    code, report = run_ingest(manifest_path=path, store_dir=tmp_path)
    assert code == 0, report
    manifest = yaml.safe_load(path.read_text())
    doc, = resolve_parser(manifest["parser"]).parse(
        REPO_ROOT / manifest["url"].removeprefix("fixture://"), manifest)
    assert doc["id"].endswith("2024-05-23;10387")
    assert doc["status"] == "in_force"
    assert [article["number"] for article in doc["articles"]] == ["1", "2", "3"]
    assert "23 DE OUTUBRO" in doc["articles"][1]["text"]
    assert "CLAUDIO CASTRO" not in doc["articles"][2]["text"]
    assert doc["capture"]["sha256"].startswith("070acaa0")
