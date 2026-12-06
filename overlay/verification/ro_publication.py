"""Replay the pinned Rondônia publication offline with Poppler (pdftotext).

Run `python3 -m overlay.verification.ro_publication` to verify the proof.
"""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urljoin


ROOT = Path(__file__).resolve().parents[2]
PROOF = Path(__file__).with_suffix(".json")
# Pins both source receipts and the reviewed article boundaries/transcription.
PROOF_SHA256 = "50b2c8178864efba0ea1aeee59e01660703219317a962b2bc5e4de041bc847d4"
SPECIMEN_ID = 12085
DATE = r"(\d{1,2}) DE JUNHO DE (\d{4})"
HEADING = re.compile(r"LEI COMPLEMENTAR N[°º] ([\d.]+), DE\s*" + DATE + r"\.")
ARTICLE = re.compile(r"Art\. (\d+)[°º]\s*(.*)")


def june_date(day, year):
    return date(int(year), 6, int(day)).isoformat()


def capture(root, receipt):
    data = (root / receipt["path"]).read_bytes()
    if sha256(data).hexdigest() != receipt["sha256"]:
        raise ValueError(f"Capture hash mismatch for {receipt['path']}")
    return data


def extract(page_text, record):
    lines = [" ".join(line.split()) for line in page_text.splitlines() if line.strip()]
    masthead, = [m for line in lines if (m := re.fullmatch(
        r"PORTO VELHO, " + DATE + r" EDIÇÃO (\d+)", line.upper()))]
    published = june_date(*masthead.groups()[:2])
    issue = int(masthead[3])
    if published != record["data_publicacao"] or record["veiculo_publicacao"] != f"D.O.E nº {issue}":
        raise ValueError("Gazette masthead differs from the SAPL publication reference")

    headings = [(i, m) for i, line in enumerate(lines) if (m := HEADING.fullmatch(line))]
    matches = [(i, m) for i, m in headings if m[1].replace(".", "") == record["numero"]]
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous selected gazette heading")
    start, heading = matches[0]
    law_date = june_date(heading[2], heading[3])
    if law_date != record["data"] or record["tipo"] != 2:
        raise ValueError("Gazette heading differs from the SAPL law type or date")
    # The next act on the very same page is the outer boundary, including any annex.
    end = next((i for i, _ in headings if i > start), None)
    if end is None:
        raise ValueError("Missing following gazette heading delimiting the reviewed act")
    act = lines[start:end]
    protocol = re.fullmatch(r"Protocolo (\d+)", act[-1])
    if not protocol or f"/sei_{protocol[1]}_" not in record["texto_integral"]:
        raise ValueError("Gazette signing protocol differs from the SAPL original text reference")

    preamble = act.index("O GOVERNADOR DO ESTADO DE RONDÔNIA:")
    summary = " ".join(act[1:preamble])
    if summary.replace("n°", "nº") != record["ementa"]:
        raise ValueError("Gazette summary differs from the SAPL ementa")
    signature = next((i for i, line in enumerate(act) if line.startswith("Palácio do Governo ")), None)
    if signature is None:
        raise ValueError("Missing gazette signature")
    if act[signature + 1:-1] != ["MARCOS JOSÉ ROCHA DOS SANTOS", "Governador"]:
        raise ValueError("Unreviewed material between signature and signing protocol")
    if any(re.search(r"\banex[oa]s?\b", line, re.I) for line in act):
        raise ValueError("Unreviewed annex in the selected act")

    articles = []
    for line in act[preamble:signature]:
        if match := ARTICLE.fullmatch(line):
            articles.append({"number": int(match[1]), "text": match[2]})
        elif articles:
            articles[-1]["text"] += " " + line
    if [article["number"] for article in articles] != [1, 2, 3]:
        raise ValueError("Expected three consecutive articles before signature")
    return {
        "sapl_id": record["id"], "law_number": heading[1].replace(".", ""),
        "law_date": law_date, "publication_date": published, "gazette_issue": issue,
        "gazette_page": 1, "protocol": protocol[1], "act_text": "\n".join(act),
        "articles": articles, "annexes": [],
    }


def _replay(root, candidate=None):
    registry = json.loads((root / "overlay/manifests/state-sources.json").read_bytes())
    row, = [entry for entry in registry if entry["uf"] == "RO"]
    sample, inventory = row["sample"], row["sapl_page"]
    reviewed = json.loads(capture(root, {"path": PROOF.relative_to(ROOT), "sha256": PROOF_SHA256}))
    for kind, receipt in (("gazette", sample), ("sapl_page", inventory)):
        if any(receipt[k] != v for k, v in reviewed["sources"][kind].items()):
            raise ValueError(f"Source receipt differs from reviewed {kind}")
    records = json.loads(capture(root, inventory))["results"]
    record, = [item for item in records if item["id"] == sample["id"]]
    if (sample["record_url"] != urljoin(inventory["url"], record["link_detail_backend"])
            or sample["original_text_url"] != record["texto_integral"]
            or sample["title"].strip() != record["__str__"].strip()):
        raise ValueError("Registry sample differs from the captured SAPL identity")
    # New publisher fields can disclose an attachment absent from the reviewed act.
    if candidate is not None and candidate != record:
        raise ValueError("SAPL identity or contents differ from the reviewed publication specimen")
    page = subprocess.run(
        ["pdftotext", "-f", "1", "-l", "1", "-layout", "-enc", "UTF-8", "-", "-"],
        input=capture(root, sample), capture_output=True, check=True, timeout=60,
    ).stdout.decode()
    result = extract(page, record)
    if (result["publication_date"] != sample["published_on"]
            or result["law_date"] != sample["law_date"]):
        raise ValueError("Registry dates differ from the gazette")
    result["sources"] = {
        kind: {field: receipt[field] for field in ("url", "path", "sha256")}
        for kind, receipt in (("gazette", sample), ("sapl_page", inventory))
    }
    if result != reviewed:
        raise ValueError("Gazette extraction differs from the complete reviewed act")
    return result, sample["fetched_at"]


def replay(root):
    proof, _ = _replay(root)
    return proof


def verified_publication(record, root=ROOT):
    """Replay the reviewed gazette for the matching publisher row, rejecting collisions."""
    original_link = record.get("texto_integral")
    if (record.get("id") != SPECIMEN_ID and record.get("link_detail_backend") != "/norma/12085"
            and not (isinstance(original_link, str) and "/12085/" in original_link)
            and (str(record.get("numero")), record.get("ano"), record.get("tipo")) != ("1233", 2024, 2)):
        return None
    proof, fetched_at = _replay(root, record)
    return {**proof, "fetched_at": fetched_at}


if __name__ == "__main__":
    replay(ROOT)
    print("Verified RO LC 1.233, DOE 100, page 1, articles 1–3.")
