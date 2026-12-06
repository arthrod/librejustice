"""São Paulo adapter for ALESP's official XML inventory and act HTML."""
import re
from html import unescape
from dataclasses import replace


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
        self.selected_acts = {}

    def inventory(self):
        url = self.manifest.get("url")
        raw = self.inventory_bytes
        if raw is None:
            raw = alesp._fetch_cached_or_remote(url, kind="xml", manifest=self.manifest)
        result = alesp.parse_alesp_normas_xml(raw, self.manifest, source_url=url, inventory_only=True)
        self.index_selected(result.documents)
        return result

    def index_selected(self, documents):
        self.selected_acts = {row["id_norma"]: row for row in documents if row.get("id_norma") in self.selected_urls}

    def fetch(self, act: Act) -> StateCapture:
        capture = self._fetch_single(act)
        if act.get("id_norma") not in self.selected_urls:
            return capture
        content = unescape(capture.content.decode("utf-8", errors="replace"))
        cited = {(alesp._kind_to_doc_type(m["kind"]), m["num"].replace(".", ""))
                 for m in alesp._AMENDING_CITE_RE.finditer(content)}
        cited.discard((act["doc_type"], act["number"]))
        if not cited:
            return capture
        if not self.selected_acts:
            self.inventory()
        dependencies = []
        for candidate in self.selected_acts.values():
            if (candidate["doc_type"], candidate["number"]) in cited:
                try:
                    dependencies.append(self._fetch_single(candidate))
                except CaptureError:
                    continue
        return replace(capture, dependencies=tuple(dependencies))

    def _fetch_single(self, act: Act) -> StateCapture:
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
        amendments = {}
        identities = {}
        ambiguous = set()
        for dependency in capture.dependencies:
            try:
                doc = self._parse_single(dependency, {})
            except ValueError:
                continue
            key = doc["doc_type"], doc["number"], doc["date"]
            identity = doc["id"], dependency.sha256
            if key in identities and identities[key] != identity:
                ambiguous.add(key)
            identities[key] = identity
            amendments[key] = alesp._build_amending_info_from_doc(doc)
        for key in ambiguous:
            amendments.pop(key)
        return self._parse_single(capture, amendments)

    def _parse_single(self, capture, amendments):
        act = capture.act
        selected = act.get("id_norma") in self.selected_urls
        doc = alesp.parse_act_html(
            capture.content, self.manifest, source_url=capture.url, fetched_at=capture.fetched_at,
            publication_date_override=act.get("publication_date"), discover_siblings=False,
            amending_acts=amendments,
        )
        legal_id = alesp._build_urn(doc_type=act["doc_type"], date_str=act["date"], number=act["number"])
        if not doc["articles"] and act.get("id_norma"):
            from .normalize import normalize
            try:
                doc = normalize(act, capture.content, capture.url, capture.sha256, capture.fetched_at)
            except ValueError:
                if selected or doc["id"] != legal_id:
                    raise
        if doc["id"] not in {legal_id, act["id"]} or (selected and doc["availability"] != "full_text"):
            raise ValueError(f"Official text does not identify or contain articles for {act['id']}")
        record_id = act.get("id_norma")
        from .acquire import linked_ficha
        linked_id = linked_ficha(capture.content)
        if record_id and linked_id and linked_id != record_id:
            raise ValueError(f"Contradictory official record identity for {act['id']}")
        if act["id"] != legal_id and record_id:
            curated_url = self.selected_urls.get(record_id)
            curated = curated_url == capture.url and list(self.selected_urls.values()).count(curated_url) == 1
            exact_ficha = capture.url == alesp.ALESP_NORMA_URL.format(id_norma=record_id)
            if not (linked_id or curated or exact_ficha):
                raise ValueError(f"Ambiguous official record identity for {act['id']}")
        doc["id"] = act["id"]
        doc.update({k: act[k] for k in ("id_norma", "propositura", "source_situation") if k in act})
        inventory_status = self.status(act)
        if doc["status"] != "revoked" or inventory_status == "revoked":
            doc["status"] = inventory_status
            doc["status_evidence"] = {"source_url": act["source_url"], "capture": act["capture"],
                                      "title": act["title"]}
        return doc

    def status(self, act: Act) -> str:
        return alesp.act_status(act["title"], act.get("source_situation"))
