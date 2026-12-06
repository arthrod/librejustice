"""Replay reviewed Imprensa Oficial editions against their SAPL identities."""
from functools import lru_cache
import json
from hashlib import sha256
from pathlib import Path
import re

from ..state_act_capture import plain
from ..statutory_articles import start_article


ROOT = Path(__file__).resolve().parents[4] / "overlay/fixtures/raw/sapl/am"


@lru_cache(maxsize=1)
def reviewed_editions():
    return json.loads((ROOT / "legisla.json").read_bytes())


def apply_reviewed_edition(doc):
    row = doc["publisher_record"]
    entry = reviewed_editions().get(str(row["id"]))
    if not entry or (row["numero"], row["ano"], row["data"], row["tipo"]) != (
            entry["number"], int(entry["date"][:4]), entry.get("catalogue_date", entry["date"]), 1):
        return
    raw = (ROOT / f'{row["id"]}-legisla.html').read_bytes()
    if sha256(raw).hexdigest() != entry["sha256"]:
        raise ValueError("Legisla.AM edition differs from reviewed capture")
    paragraphs = [plain(p) for p in re.findall(r"<p\b[^>]*>(.*?)</p>", raw.decode(), re.I | re.S)]
    heading = paragraphs.index(entry["heading"])
    start = paragraphs.index("LEI:", heading) + 1
    end = paragraphs.index(entry["signature"], start)
    articles = []
    for paragraph in paragraphs[start:end]:
        marker = re.match(r"Art\. (\d+)(?:º|\.) ", paragraph)
        if marker:
            articles.append(start_article(marker[1], paragraph, []))
        else:
            articles[-1]["text"] += "\n" + paragraph
    if [a["number"] for a in articles] != [str(i) for i in range(1, entry["articles"] + 1)]:
        raise ValueError("unexpected article sequence in Legisla.AM edition")
    note = next(p for p in paragraphs[end:] if p.startswith("Este texto não substitui o "))
    if "edition_note" in entry:
        note += " " + entry["edition_note"]
    if "catalogue_date" in entry:
        doc.update(catalogue_date=row["data"], date=entry["date"], date_source="signed_original",
                   publication_date=entry["publication_date"],
                   title=entry["heading"])
    doc.pop("metadata_only_reason")
    doc.update(articles=articles, text="\n".join(a["text"] for a in articles),
               availability="full_text", source_url=entry["url"], fetched_at=entry["fetched_at"],
               publisher_edition_note=note, capture=dict(sha256=entry["sha256"], media_type="text/html",
                                                         role="original_text", retrieved_at=entry["fetched_at"]))
