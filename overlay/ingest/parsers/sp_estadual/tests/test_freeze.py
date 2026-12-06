import json
import subprocess
import sys


def test_frozen_inventory_counts_numbered_decrees_separately(tmp_path):
    source = tmp_path / "normas.xml"
    source.write_text("<normas>" + "".join(
        f"<norma><idNorma>{index}</idNorma><idTipo>{kind}</idTipo><numero>{number}</numero></norma>"
        for index, (kind, number) in enumerate([("9", "1"), ("3", "10"), ("3", ""), ("25", "")], 1)
    ) + "</normas>")
    result = subprocess.run([sys.executable, "-m", "overlay.ingest.parsers.sp_estadual.freeze", str(source)],
                            capture_output=True, text=True)
    assert result.returncode == 0
    assert json.loads(result.stdout)["tiers"] == {"A": 1, "B": 2, "C": 1}
