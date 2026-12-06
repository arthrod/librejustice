"""Replay the Imprensa Oficial edition of Amazonas Law 2.368-D/1995."""
from hashlib import sha256
from pathlib import Path
import re

from ..state_act_capture import plain
from ..statutory_articles import start_article


URL = "https://legisla.imprensaoficial.am.gov.br/diario_am/12/1995/12/7753"
DIGEST = "c900a5615a764381af31fb1e71ba44f6f1c4731efbe015fc72d5a3aa1e3af693"
FETCHED = "2026-12-06T08:52:45+00:00"
CAPTURE = Path(__file__).resolve().parents[4] / "overlay/fixtures/raw/sapl/am/10333-legisla.html"


def apply_fund_law(doc):
    row = doc["publisher_record"]
    if (row["id"], row["numero"], row["ano"], row["data"], row["tipo"]) != (
            10333, "2368-D", 1995, "1995-12-22", 1):
        return
    raw = CAPTURE.read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Legisla.AM edition differs from reviewed capture")
    paragraphs = [plain(p) for p in re.findall(r"<p\b[^>]*>(.*?)</p>", raw.decode(), re.I | re.S)]
    heading = paragraphs.index("LEI N.º 2.368-D, DE 22 DE DEZEMBRO DE 1995")
    start = paragraphs.index("LEI:", heading) + 1
    end = paragraphs.index("GABINETE DO GOVERNADOR DO ESTADO DO AMAZONAS, em Manaus, 22 de dezembro de 1995.", start)
    articles = []
    for paragraph in paragraphs[start:end]:
        marker = re.match(r"Art\. (\d+)º ", paragraph)
        if marker:
            articles.append(start_article(marker[1], paragraph, []))
        else:
            articles[-1]["text"] += "\n" + paragraph
    if [a["number"] for a in articles] != list("12345"):
        raise ValueError("unexpected article sequence in Legisla.AM edition")
    note = next(p for p in paragraphs[end:] if p.startswith("Este texto não substitui o republicado"))
    doc.pop("metadata_only_reason")
    doc.update(articles=articles, text="\n".join(a["text"] for a in articles),
               availability="full_text", source_url=URL, fetched_at=FETCHED,
               publisher_edition_note=note, capture=dict(sha256=DIGEST, media_type="text/html",
                                                         role="original_text", retrieved_at=FETCHED))
