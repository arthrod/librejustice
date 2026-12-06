"""Replay only the individual acts identified by the frozen E1 PDF survey."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from overlay.ingest.parsers.commencement import publication_clause
from overlay.ingest.core.runner import InventoryResult, MANIFESTS_DIR, REPO_ROOT
from overlay.ingest.core.state_adapter import StateCapture
from .tocantins import annotated_body
from overlay.ingest.parsers.statutory_articles import ALESP, append_paragraph, start_article


def pdf_text(content, *options, order="layout"):
    return subprocess.run(
        ["pdftotext", "-" + order, *options, "-enc", "UTF-8", "-", "-"],
        input=content, capture_output=True, check=True, timeout=60,
    ).stdout.decode("utf-8")


def verified_body(content, profile, *, uf=None):
    # Keep form feeds: some samples are gazettes with neighboring acts.
    pages = pdf_text(content, order=profile.get("extraction_order", "layout")).split("\f")
    if pages.pop() != "" or len(pages) != profile["pages"]:
        raise ValueError("Incomplete PDF page extraction")
    selected = pages[profile["page_start"] - 1:profile["page_end"]]
    if "visually_verified_sha256" in profile:
        # The reviewed image is the identity witness for a scan without a text layer.
        if (not profile["metadata_only_reason"]
                or sha256(content).hexdigest() != profile["visually_verified_sha256"]):
            raise ValueError("Scan differs from visually verified official act")
        return "", []
    # Each box is (page, x, y, width, height) in PDF points, in reading order.
    if "regions" in profile:
        selected = [
            pdf_text(content, "-f", str(page), "-l", str(page), "-r", "72",
                     "-x", str(x), "-y", str(y), "-W", str(width), "-H", str(height))
            for page, x, y, width, height in profile["regions"]
        ]
    lines = [" ".join(line.split()) for page in selected for line in page.splitlines()]
    if prefix := profile.get("page_header_prefix"):
        # The MT page header shares a line with the continuation of a species name.
        lines = [line.removeprefix(prefix) for line in lines]
    if lines.count(profile["heading"]) != 1:
        raise ValueError("Expected unique official act heading")
    first = lines.index(profile["heading"])
    end = lines.index(profile["last_line"], first) + 1
    body = [line for line in lines[first:end] if line and line not in profile["skip_lines"]]
    text = "\n".join(body)
    if sha256(text.encode()).hexdigest() != profile["body_sha256"]:
        raise ValueError("Extracted statutory text differs from verified transcription")

    if profile.get("metadata_only_reason") and "article_count" not in profile:
        return text, []
    expected = [str(n) for n in range(1, profile["article_count"] + 1)]
    if uf == "to":
        return annotated_body(body, expected)
    if reviewed := profile.get("reviewed_transcription"):
        # Roraima's scanned page is legible, but its embedded OCR corrupts even
        # the article numbers. Check the reviewed text as well as the source.
        transcription = Path(__file__).with_name(reviewed).read_bytes()
        if sha256(transcription).hexdigest() != profile["transcription_sha256"]:
            raise ValueError("Reviewed transcription differs from the verified copy")
        body = transcription.decode("utf-8").splitlines()
        text = "\n".join(body)

    article_end = body.index(profile["article_last_line"]) + 1 if "article_last_line" in profile else len(body)
    articles = []
    for line in body[:article_end]:
        number = ALESP.match_article_start(line)
        if number is not None:
            articles.append(start_article(number, line, []))
        elif articles:
            append_paragraph(articles[-1], line)
    if [article["number"] for article in articles] != expected:
        raise ValueError("Official article boundaries differ from frozen evidence")
    return text, articles


class StateAdapter:
    def __init__(self, raw_input, manifest):
        self.raw_input = raw_input
        self.manifest = manifest
        uf = manifest["source_id"].removesuffix("_estadual")
        profiles = json.loads(Path(__file__).with_name("evidence.json").read_bytes())
        self.uf = uf
        self.profile = profiles[uf.upper()]
        survey = json.loads((MANIFESTS_DIR / "state-sources.json").read_bytes())
        row, = [row for row in survey if row["uf"] == uf.upper()]
        self.sample = row["sample"]
        self.gazette = row["gazette"] if self.profile.get("text_capture") == "gazette" else None
        profile = self.profile
        self.identifier = f"urn:jl:{uf}_estadual:lei:{profile['date']};{profile['number']}"
        if (manifest["source_id"] != f"{uf}_estadual"
                or manifest["jurisdiction"] != f"br.{uf}.estadual"
                or manifest["core_set"] != [self.identifier]
                or manifest["url"] != "fixture://" + self.sample["path"]
                or manifest["text_source"] != self.sample["url"]
                or self.sample.get("law_date", profile["date"]) != profile["date"]):
            raise ValueError("Manifest identity differs from the frozen state sample")

    def inventory(self):
        return InventoryResult(1, [self.sample])

    def fetch(self, act):
        raw = self.raw_input
        content = raw if isinstance(raw, bytes) else Path(raw).read_bytes()
        dependencies = ()
        if gazette := self.gazette:
            dependencies = (StateCapture(gazette, gazette["url"], (REPO_ROOT / gazette["path"]).read_bytes(),
                                         gazette["fetched_at"]),)
        return StateCapture(act, act["url"], content, act["fetched_at"], dependencies)

    def status(self, act):
        # Neither original publication nor a commencement clause verifies current force.
        return "unknown"

    def parse(self, capture):
        sample, profile = self.sample, self.profile
        if (capture.act != sample or capture.url != sample["url"]
                or capture.fetched_at != sample["fetched_at"] or capture.sha256 != sample["sha256"]):
            raise ValueError("PDF capture differs from the frozen official sample")
        body_capture = capture
        if gazette := self.gazette:
            body_capture, = capture.dependencies
            if (body_capture.act != gazette or body_capture.url != gazette["url"]
                    or body_capture.fetched_at != gazette["fetched_at"]
                    or body_capture.sha256 != gazette["sha256"]):
                raise ValueError("Gazette differs from the frozen official edition")
        text, articles = verified_body(body_capture.content, profile, uf=self.uf)
        reason = profile.get("metadata_only_reason")
        capture_role = profile.get("capture_role", "consolidated_text" if profile.get("consolidated") else "original_text")
        doc = {
            "id": self.identifier, "source_id": self.manifest["source_id"],
            "jurisdiction": self.manifest["jurisdiction"], "doc_type": "lei",
            "number": profile["number"], "date": profile["date"], "title": sample["title"],
            "text": "" if reason else text, "articles": [] if reason else articles,
            "availability": "metadata_only" if reason else "full_text",
            "consolidated": capture_role == "consolidated_text", "status": self.status(sample),
            "licence": self.manifest["licence_note"], "source_url": capture.url,
            "fetched_at": capture.fetched_at, "schema_version": self.manifest["schema_version"],
            "capture": {"sha256": sample["sha256"], "media_type": "application/pdf",
                        "role": capture_role, "retrieved_at": capture.fetched_at},
            "facsimile": {"source_url": body_capture.url, "capture_path": body_capture.act["path"],
                          "pages": profile["pages"], "article_page_start": profile["page_start"],
                          "article_page_end": profile["page_end"],
                          "identity_method": profile.get("identity_method", "official_pdf_heading")},
            "record_url": sample["record_url"],
        }
        if "locator" in profile:
            doc["facsimile"]["locator"] = profile["locator"]
            doc["facsimile"]["heading"] = profile["heading"]
        if "publication_source" in sample:
            doc["publication_source"] = sample["publication_source"]
        if self.gazette:
            doc["facsimile"].update(sha256=body_capture.sha256, fetched_at=body_capture.fetched_at)
        if publication := sample.get("publication_date") or sample.get("published_on"):
            doc["publication_date"] = publication
            if capture_role == "original_text" and not reason:
                doc.update(publication_clause(doc["articles"], publication))
        if reason:
            doc["metadata_only_reason"] = reason
        return doc


def parse_inventory(raw_input, manifest):
    adapter = StateAdapter(raw_input, manifest)
    inventory = adapter.inventory()
    return InventoryResult(inventory.inventory_count, [
        adapter.parse(adapter.fetch(act)) for act in inventory.documents
    ])


def parse(raw_input, manifest):
    return parse_inventory(raw_input, manifest).documents
