import gzip
import hashlib
import json

import pytest

from overlay.ci.state_recovery_coverage import audit_candidate


def line(doc):
    return json.dumps(doc).encode() + b"\n"


@pytest.fixture
def snapshots(tmp_path):
    types = ("9", "9", "3", "19", "3")
    xml = ("<normas>" + "".join(
        f"<norma><idNorma>{i}</idNorma><idTipo>{kind}</idTipo><numero>1</numero>"
        "<data>01/01/2000</data></norma>" for i, kind in enumerate(types, 1)
    ) + "</normas>").encode()
    (tmp_path / "normas.xml.gz").write_bytes(gzip.compress(xml))
    (tmp_path / "summary.json").write_text(json.dumps({
        "sha256": hashlib.sha256(xml).hexdigest(), "inventory_count": 5,
    }))
    rows = [dict(id_norma=str(i), id=f"act-{i}", source_id="sp_estadual",
                 availability="metadata_only", acquisition_status="no_body") for i in range(1, 5)]
    full = dict(availability="full_text", text="Art. 1.º ...", source_url="https://www.al.sp.gov.br/a",
                capture={"role": "original_text", "sha256": "a" * 64})
    rows[1].update(full)
    baseline = tmp_path / "baseline.jsonl"
    baseline.write_bytes(b"".join(map(line, rows)))
    rows[0].update(full)
    candidate = tmp_path / "candidate.jsonl"
    candidate.write_bytes(b"".join(map(line, rows)))
    return baseline, candidate, {"1": hashlib.sha256(line(rows[0])).hexdigest()}, rows


def test_snapshot_counts_include_missing_official_ids(tmp_path, snapshots):
    baseline, candidate, verified, _ = snapshots
    report = audit_candidate(baseline, candidate, verified, tmp_path)
    assert report["baseline"]["tiers"]["A"]["metadata_only"] == 1
    assert report["candidate"]["tiers"]["A"]["full_text"] == 2
    assert report["candidate"]["tiers"]["B"]["failed"] == 1
    assert report["candidate"]["tiers"]["C"]["metadata_only"] == 1
    assert report["verified_gain_ids"] == ["1"]


@pytest.mark.parametrize("tamper", ["changed_text", "missing_receipt", "stale_receipt", "delete",
                                    "reorder", "id", "wrong_tier", "duplicate"])
def test_audit_fails_closed_on_hidden_regressions(tmp_path, snapshots, tamper):
    baseline, candidate, verified, rows = snapshots
    if tamper == "changed_text":
        rows[1]["capture"]["sha256"] = "b" * 64
    elif tamper == "delete":
        rows.pop()
    elif tamper == "duplicate":
        rows.append(rows[-1])
    elif tamper == "missing_receipt":
        verified.clear()
    elif tamper == "stale_receipt":
        verified["1"] = "f" * 64
    elif tamper == "reorder":
        rows.reverse()
    elif tamper == "id":
        rows[0]["id"] = "another-act"
        verified["1"] = hashlib.sha256(line(rows[0])).hexdigest()
    elif tamper == "wrong_tier":
        rows[2].update({k: rows[0][k] for k in ("availability", "text", "source_url", "capture")})
        verified["3"] = hashlib.sha256(line(rows[2])).hexdigest()
    candidate.write_bytes(b"".join(map(line, rows)))
    with pytest.raises(ValueError):
        audit_candidate(baseline, candidate, verified, tmp_path)
