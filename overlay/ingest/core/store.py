from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_STORE_DIR = REPO_ROOT / "overlay" / "data" / "store"


def now_iso_utc() -> str:
    """Return current UTC ISO-8601 timestamp, honoring JL_FIXED_NOW when set."""
    fixed = os.environ.get("JL_FIXED_NOW", "").strip()
    if fixed:
        return fixed
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_store_dir(store_dir: str | Path | None = None) -> Path:
    """Resolve the overlay JSONL store directory."""
    if store_dir is not None:
        return Path(store_dir)
    env_dir = os.environ.get("JL_OVERLAY_STORE_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return DEFAULT_STORE_DIR


def content_digest(doc: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 digest over document content.

    Ignores run/fetch timestamps (top-level ``fetched_at`` and ``capture.retrieved_at``)
    while preserving content fields including ``capture.sha256``, ``media_type``, and ``role``.
    """
    comparable = {k: v for k, v in doc.items() if k != "fetched_at"}
    capture = comparable.get("capture")
    if isinstance(capture, dict):
        comparable["capture"] = {k: v for k, v in capture.items() if k != "retrieved_at"}
    discovery = comparable.get("discovery")
    if isinstance(discovery, dict) and isinstance(discovery.get("capture"), dict):
        comparable["discovery"] = {
            **discovery, "capture": {k: v for k, v in discovery["capture"].items() if k != "retrieved_at"},
        }
    canonical = json.dumps(comparable, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def previous_alesp_ids(doc_id, publisher_id):
    prefix = "urn:jl:sp_estadual:"
    sequence = f";seq-alesp-{publisher_id}"
    if not publisher_id or not doc_id.startswith(prefix) or not doc_id.endswith(sequence):
        return ()
    identity = doc_id[len(prefix):-len(sequence)]
    old_prefix = "urn:lex:br;sao.paulo:estadual:" + identity
    return (old_prefix + ";0", old_prefix + sequence, f"{prefix}{identity};{publisher_id}")


class JsonlStore:
    """JSON Lines store keyed by document ID with deduplication and incremental updates."""

    def __init__(self, source_id: str, store_dir: str | Path | None = None) -> None:
        self.source_id = source_id
        self.store_dir = resolve_store_dir(store_dir)
        self.path = self.store_dir / f"{source_id}.jsonl"
        self.reports_dir = self.store_dir / "reports"
        self.checkpoint_dir = self.store_dir / ".checkpoints"
        self.checkpoint_path = self.checkpoint_dir / f"{source_id}.checkpoint.json"
        self._checkpoint_tip: str | None = None
        self._records: dict[str, dict[str, Any]] = {}
        self._digests: dict[str, str] = {}
        self._alep_metadata: dict[tuple[str, int], set[str]] = {}
        self._dirty = False
        self.load()

    def load(self) -> dict[str, dict[str, Any]]:
        self._alep_metadata.clear()
        self._records.clear()
        self._digests.clear()
        if not self.path.exists():
            return self._records
        with self.path.open(encoding="utf-8") as stream:
            for line_no, raw_line in enumerate(stream, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                record = json.loads(line)
                if not isinstance(record, dict) or "id" not in record:
                    raise ValueError(f"Malformed JSONL record in {self.path}:{line_no}")
                doc_id = str(record["id"])
                self._index_alep_metadata(record)
                self._records[doc_id] = record
                self._digests[doc_id] = content_digest(record)
        return self._records

    @property
    def dirty(self) -> bool:
        return self._dirty

    def _migrate_alesp_sequence(self, doc_id, publisher_id):
        old_ids = previous_alesp_ids(doc_id, publisher_id)
        for old_id in old_ids:
            old = self._records.get(old_id)
            if old and str(old.get("id_norma")) == str(publisher_id):
                if doc_id in self._records:
                    raise ValueError(f"Ambiguous ALESP migration for {doc_id}")
                migrated = dict(old, id=doc_id)
                self._records[doc_id] = migrated
                self._digests[doc_id] = content_digest(migrated)
                del self._records[old_id], self._digests[old_id]
                self._dirty = True
                return True
        return False

    def _alep_key(self, doc):
        if self.source_id != "pr_estadual":
            return None
        evidence = doc.get("alep_evidence") or {}
        capture = evidence.get("capture") or {}
        publisher_id = evidence.get("publisher_id")
        if (evidence.get("source_url") == "http://webservices.assembleia.pr.leg.br/api/public/norma-legal/filtrar"
                and capture.get("role") == "inventory"
                and re.fullmatch(r"[a-f0-9]{64}", str(capture.get("sha256", "")))
                and type(publisher_id) is int and publisher_id > 0 and doc.get("doc_type")):
            return doc["doc_type"], publisher_id
        return None

    def _index_alep_metadata(self, doc):
        if doc.get("availability") == "metadata_only" and not doc.get("publisher_id"):
            key = self._alep_key(doc)
            if key:
                self._alep_metadata.setdefault(key, set()).add(doc["id"])

    def _migrate_alep_metadata(self, doc):
        key = self._alep_key(doc)
        migrated = False
        for alias in self._alep_metadata.pop(key, ()):
            old = self._records.get(alias)
            if (alias != doc["id"] and old and not old.get("publisher_id")
                    and old.get("availability") == "metadata_only" and self._alep_key(old) == key):
                del self._records[alias], self._digests[alias]
                self._dirty = migrated = True
        return migrated

    def upsert(self, doc: dict[str, Any], *, authoritative: bool = False) -> str:
        """Insert or update a validated normalized document.

        Returns one of: 'new', 'duplicate', or 'updated'.
        """
        doc_id = str(doc["id"])
        migrated = self.source_id == "sp_estadual" and self._migrate_alesp_sequence(
            doc_id, doc.get("id_norma")
        )
        if self.source_id == "rj_estadual" and doc.get("date_source") == "signed_original":
            alias = f"urn:lex:br;rio.de.janeiro:estadual:lei:{doc['catalogue_date']};{doc['number']}"
            old = self._records.get(alias)
            if (alias != doc_id and old and old.get("source_url") == doc.get("source_url")
                    and old.get("capture", {}).get("sha256") == doc["capture"]["sha256"]):
                del self._records[alias]
                migrated = True
        if self.source_id == "pr_estadual":
            migrated = self._migrate_alep_metadata(doc)
        existing = self._records.get(doc_id)
        if (self.source_id == "rj_estadual" and existing
                and doc.get("metadata_only_reason") == "missing_detailed_budget_annexes"
                and doc.get("source_url") == existing.get("source_url")
                and doc.get("capture", {}).get("sha256") == existing.get("capture", {}).get("sha256")
                and doc.get("capture", {}).get("sha256")):
            authoritative = True
        if (not authoritative and existing and existing.get("availability") == "full_text"
                and doc.get("availability") == "metadata_only"):
            capture = doc.get("capture") or {}
            evidence = doc.get("status_evidence") or {}
            if (self.source_id == "federal" and capture.get("role") == "act_record"
                    and evidence.get("source_url") == f"https://legis.senado.leg.br/dadosabertos/legislacao/urn?urn={doc_id}"
                    and re.fullmatch(r"[a-f0-9]{64}", str(capture.get("sha256", "")))
                    and evidence.get("sha256") == capture["sha256"]
                    and isinstance(doc.get("act_history"), list)):
                observed = doc["fetched_at"]
                prior = existing.get("status_observed_at", existing["fetched_at"])
                if observed < prior or evidence == existing.get("status_evidence"):
                    return "duplicate"
                doc = dict(existing, status=doc["status"], status_evidence=evidence,
                           act_history=doc["act_history"], status_observed_at=observed)
            elif (self.source_id == "sp_estadual" and doc.get("id_norma")
                    and doc["id_norma"] == existing.get("id_norma")
                    and "source_situation" in doc and doc.get("status") in {"unknown", "revoked"}
                    and (existing.get("status") != "revoked" or doc["status"] == "revoked")
                    and capture.get("role") == "inventory"
                    and re.fullmatch(r"[a-f0-9]{64}", str(capture.get("sha256", "")))):
                doc = dict(existing, status=doc["status"], source_situation=doc["source_situation"],
                           status_evidence={"source_url": doc.get("source_url"), "capture": capture,
                                            "title": doc.get("title")})
            else:
                return "updated" if migrated else "duplicate"
        digest = content_digest(doc)
        discovery = doc.get("discovery") or {}
        alias = discovery.get("id")
        original = self._records.get(alias)
        replaced_alias = migrated
        if (original and alias != doc_id and doc.get("availability") == "full_text"
                and original.get("availability") == "metadata_only"
                and (discovery.get("identity_lookup") or {}).get("sha256")
                and discovery.get("source_url") == original.get("source_url")
                and (discovery.get("capture") or {}).get("sha256")
                and discovery["capture"]["sha256"] == (original.get("capture") or {}).get("sha256")):
            del self._records[alias], self._digests[alias]
            self._dirty = replaced_alias = True
        self._index_alep_metadata(doc)
        if doc_id not in self._records:
            self._records[doc_id] = dict(doc)
            self._digests[doc_id] = digest
            self._dirty = True
            return "updated" if replaced_alias else "new"
        if self._digests[doc_id] == digest:
            return "updated" if replaced_alias else "duplicate"
        self._records[doc_id] = dict(doc)
        self._digests[doc_id] = digest
        self._dirty = True
        return "updated"

    def retain_ids(self, ids: set[str]) -> None:
        """Remove records absent from an authoritative snapshot."""
        for identifier in self._records.keys() - ids:
            del self._records[identifier], self._digests[identifier]
            self._dirty = True

    def records(self) -> list[dict[str, Any]]:
        return list(self._records.values())

    def ids(self) -> list[str]:
        return list(self._records.keys())

    def __len__(self) -> int:
        return len(self._records)

    def save(self) -> Path:
        self.store_dir.mkdir(parents=True, exist_ok=True)
        lines = [
            json.dumps(
                self._records[doc_id],
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            )
            for doc_id in sorted(self._records)
        ]
        payload = ("\n".join(lines) + "\n") if lines else ""
        self._atomic_write(self.path, payload)
        self._dirty = False
        return self.path

    def save_report(self, report: dict[str, Any]) -> Path:
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        report_path = self.reports_dir / f"{self.source_id}.json"
        payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        self._atomic_write(report_path, payload)
        return report_path

    def publish_snapshot(self, report: dict[str, Any]) -> None:
        """Switch both reader paths to a staged generation under the source writer lock."""
        generations = self.store_dir / ".snapshots" / self.source_id
        generations.mkdir(parents=True, exist_ok=True)
        current = generations / "current"
        receipt = self.reports_dir / f"{self.source_id}.json"
        self.reports_dir.mkdir(parents=True, exist_ok=True)

        def link(target, path):
            relative = os.path.relpath(target, path.parent)
            if path.is_symlink() and os.readlink(path) == relative:
                return
            temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
            temporary.symlink_to(relative)
            os.replace(temporary, path)

        with tempfile.TemporaryDirectory(dir=generations) as work:
            stage = Path(work)
            staged = JsonlStore(self.source_id, stage)
            if self.dirty or not self.path.exists():
                staged._records = self._records
                staged.save()
            else:
                os.link(self.path.resolve(), staged.path)
            staged.save_report(report)
            generation = generations / ("generation-" + uuid.uuid4().hex)
            os.replace(stage, generation)

        paths = (self.path, receipt)
        def managed(path):
            target = current / path.relative_to(self.store_dir)
            return path.is_symlink() and os.readlink(path) == os.path.relpath(target, path.parent)

        if any(path.exists() and not managed(path) for path in paths):
            # Keep both legacy public paths readable during their conversion to links.
            seed = generations / ("generation-" + uuid.uuid4().hex)
            seed.mkdir()
            for path in paths:
                if path.exists():
                    dest = seed / path.relative_to(self.store_dir)
                    dest.parent.mkdir(exist_ok=True)
                    os.link(path.resolve(), dest)
            link(seed, current)

        for path in paths:
            link(current / path.relative_to(self.store_dir), path)
        previous = current.resolve() if current.is_symlink() else None
        link(generation, current)
        # A reader can pin current.resolve() across a refresh. Keep its immediate
        # predecessor, and remove obsolete generations under this source's lock.
        for entry in generations.iterdir():
            if (re.fullmatch(r"generation-[0-9a-f]{32}", entry.name)
                    and entry.resolve() not in {generation.resolve(), previous}):
                shutil.rmtree(entry)

    def load_checkpoint(self) -> dict[str, Any] | None:
        if not self.checkpoint_path.exists():
            return None
        data = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise TypeError(f"Malformed checkpoint file {self.checkpoint_path}")
        if "checkpoint_version" not in data:
            self._checkpoint_tip = None
            return data
        if data.pop("checkpoint_version") != 2:
            raise ValueError("Unsupported checkpoint version")

        tip = data.pop("tip", "")
        if not isinstance(tip, str):
            raise ValueError("Missing checkpoint batch reference")
        cursor = tip
        batches = []
        seen = set()
        while cursor is not None:
            if (
                not isinstance(cursor, str)
                or uuid.UUID(hex=cursor).hex != cursor
                or cursor in seen
            ):
                raise ValueError("Invalid checkpoint batch reference")
            seen.add(cursor)
            batch = json.loads(self._batch_path(cursor).read_text(encoding="utf-8"))
            if not isinstance(batch, dict) or "previous" not in batch:
                raise ValueError("Malformed checkpoint batch")
            batches.append(batch)
            cursor = batch["previous"]

        for key in ("committed_docs", "failed_records", "errors"):
            data[key] = []
            for batch in reversed(batches):
                if not isinstance(batch.get(key), list):
                    raise ValueError(f"Malformed checkpoint batch field {key}")
                data[key].extend(batch[key])
        if len(data["committed_docs"]) + len(data["failed_records"]) != data.get("committed_count"):
            raise ValueError("Checkpoint record count mismatch")
        self._checkpoint_tip = tip
        return data

    def _batch_path(self, token: str) -> Path:
        return self.checkpoint_dir / f"{self.source_id}.{token}.batch.json"

    def append_checkpoint(self, state: dict[str, Any], batch: dict[str, Any]) -> None:
        token = uuid.uuid4().hex
        payload = json.dumps(
            dict(batch, previous=self._checkpoint_tip), ensure_ascii=False, separators=(",", ":")
        )
        self._atomic_write(self._batch_path(token), payload)
        self.save_checkpoint(dict(state, checkpoint_version=2, tip=token))
        self._checkpoint_tip = token

    @property
    def has_checkpoint_batches(self) -> bool:
        return self._checkpoint_tip is not None

    def save_checkpoint(self, state: dict[str, Any]) -> Path:
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(state, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
        self._atomic_write(self.checkpoint_path, payload)
        return self.checkpoint_path

    def clear_checkpoint(self) -> None:
        if self.checkpoint_path.exists():
            self.checkpoint_path.unlink()
        self._checkpoint_tip = None
        for batch in self.checkpoint_dir.glob(f"{self.source_id}.*.batch.json"):
            batch.unlink(missing_ok=True)
        if self.checkpoint_dir.exists():
            try:
                self.checkpoint_dir.rmdir()
            except OSError:
                pass

    @staticmethod
    def _atomic_write(target: Path, content: str) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(content)
            os.replace(tmp_path, target)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink()
            raise
