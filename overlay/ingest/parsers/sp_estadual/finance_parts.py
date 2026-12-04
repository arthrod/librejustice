"""Preserve the separately published volumes of the Finance Secretariat's PPA."""
from datetime import datetime, timezone
from html.parser import HTMLParser
import hashlib
import json
import re
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit

from .acquire import atomic_gzip, fetch_bytes


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []
        self.url = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.url = dict(attrs).get("href")
            self.label = []

    def handle_data(self, data):
        if self.url:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.url:
            self.items.append((self.url, " ".join("".join(self.label).split())))
            self.url = None


def volume_set(raw, source, number, year):
    links = Links()
    links.feed(raw.decode("utf-8-sig"))
    main = None
    annexes = []
    for href, label in links.items:
        url = urljoin(source, href)
        if main and not re.fullmatch(r"Anexo [IVXL]+", label, re.I):
            break
        if urlsplit(url).hostname != urlsplit(source).hostname or not urlsplit(url).path.lower().endswith(".pdf"):
            if main:
                return None
            continue
        if main:
            annexes.append(url)
        elif re.search(r"^Lei\s+.*?([\d.]+)/" + str(year) + r"\s*[-–]\s*Institui o PPA", label, re.I):
            if re.search(r"(?<!\d)" + re.escape(number) + "/" + str(year), label.replace(".", "")):
                main = url
    return (main, annexes) if main and annexes else None


def recover(root, db, record):
    from .budgets import HOST, check_identity
    dates = re.search(r"\b(20\d{2})\s*[-–]\s*(20\d{2})\b", record.get("dsEmenta") or "")
    if not dates or "plurianual" not in record["dsEmenta"].lower():
        return False
    url = HOST + f"/servicos/planejamento/Paginas/ppa{dates[1]}-{dates[2]}.aspx"
    try:
        page = fetch_bytes(url)
    except HTTPError as exc:
        if exc.code in (404, 410):
            return False
        raise
    group = volume_set(page, url, str(record["nuNorma"]), record["data"][-4:])
    if not group:
        return False
    body_url, annexes = group
    primary = fetch_bytes(body_url)
    if not check_identity(primary, record):
        return False
    fetched = datetime.now(timezone.utc).isoformat()
    sha = hashlib.sha256(primary).hexdigest()
    page_sha = hashlib.sha256(page).hexdigest()
    page_file = f"finance/listings/{page_sha}.html.gz"
    atomic_gzip(root / page_file, page)
    atomic_gzip(root / "blobs" / sha[:2] / (sha + ".gz"), primary)
    evidence = {"url": url, "file": page_file, "sha256": page_sha,
                "media_type": "text/html", "retrieved_at": fetched}
    with db:
        db.execute("INSERT OR REPLACE INTO finance_parts VALUES(?,?,?,?)",
                   (str(record["idNorma"]), sha, json.dumps(annexes), json.dumps(evidence)))
        db.execute("UPDATE acts SET state='captured',url=?,sha=?,fetched=?,error=NULL WHERE id=?",
                   (body_url, sha, fetched, str(record["idNorma"])))
    return True
