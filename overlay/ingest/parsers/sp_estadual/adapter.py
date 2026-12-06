"""São Paulo adapter for ALESP's official XML inventory and act HTML."""

from overlay.ingest.core.state_adapter import Act, StateCapture
from . import alesp


class CaptureError(OSError):
    def __init__(self, url, cause):
        super().__init__(str(cause))
        self.url = url


class StateAdapter:
    def __init__(self, manifest, *, inventory_bytes=None, selected_urls=None):
        self.manifest = manifest
        self.inventory_bytes = inventory_bytes
        query = manifest.get("index_count_query", {})
        self.selected_urls = query.get("full_text_acts", {}) if selected_urls is None else selected_urls
        self.amending_acts = {}

    def inventory(self):
        url = self.manifest.get("url")
        raw = self.inventory_bytes
        if raw is None:
            raw = alesp._fetch_cached_or_remote(url, kind="xml", manifest=self.manifest)
        return alesp.parse_alesp_normas_xml(raw, self.manifest, source_url=url, inventory_only=True)

    def fetch(self, act: Act) -> StateCapture:
        record_id = act.get("id_norma", "")
        selected_url = self.selected_urls.get(record_id)
        urls = [selected_url] if selected_url else alesp._candidate_act_urls(
            doc_type=act["doc_type"], date_str=act["date"], number=act["number"],
            url_ficha=act["source_url"], id_norma=record_id,
        )
        for index, url in enumerate(urls):
            try:
                body = alesp._fetch_cached_or_remote(url, kind="html", manifest=self.manifest)
            except Exception as exc:
                if index + 1 == len(urls):
                    raise CaptureError(url, exc) from exc
            else:
                return StateCapture(act, url, body, alesp.now_iso_utc())
        raise ValueError(f"No official capture URL for {act['id']}")

    def parse(self, capture: StateCapture) -> Act:
        act = capture.act
        selected = act.get("id_norma") in self.selected_urls
        doc = alesp.parse_act_html(
            capture.content, self.manifest, source_url=capture.url, fetched_at=capture.fetched_at,
            publication_date_override=act.get("publication_date"), discover_siblings=False,
            amending_acts=self.amending_acts,
        )
        legal_id = alesp._build_urn(doc_type=act["doc_type"], date_str=act["date"], number=act["number"])
        if doc["id"] != legal_id or (selected and not doc["articles"]):
            raise ValueError(f"Official text does not identify or contain articles for {act['id']}")
        doc["id"] = act["id"]
        if selected:
            self.amending_acts[act["doc_type"], act["number"], act["date"]] = alesp._build_amending_info_from_doc(doc)
        doc.update({k: act[k] for k in ("id_norma", "propositura", "source_situation") if k in act})
        inventory_status = self.status(act)
        if doc["status"] != "revoked" or inventory_status == "revoked":
            doc["status"] = inventory_status
            doc["status_evidence"] = {"source_url": act["source_url"], "capture": act["capture"],
                                      "title": act["title"]}
        return doc

    def status(self, act: Act) -> str:
        return alesp.act_status(act["title"], act.get("source_situation"))
