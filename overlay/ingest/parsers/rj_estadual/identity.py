"""Reconcile publisher aliases supported by independent act captures."""
from urllib.parse import urlsplit


LAW_535_CANONICAL = "ccd28a1d587b1add7bd387748d0441722e3d8c80a633c1baee7384390cb21d80"
LAW_535_ALIAS = "23861ef4d658a9963b86747897f843df2a74639926d21fa9ed9f419efcfb2d7f"


def publisher_id(url):
    return urlsplit(url).path.rsplit("/", 1)[-1].lower()


def merge_verified_aliases(documents):
    by_digest = {doc["capture"]["sha256"]: doc for doc in documents}
    canonical = by_digest.get(LAW_535_CANONICAL)
    alias = by_digest.get(LAW_535_ALIAS)
    if canonical is None or alias is None:
        return documents
    fields = ("id", "number", "date", "publication_date", "commencement_date",
              "retroactive_effects_from", "status", "consolidated", "articles")
    if (canonical.get("availability") != "full_text" or alias.get("availability") != "full_text"
            or any(canonical.get(key) != alias.get(key) for key in fields)):
        raise ValueError("verified ALERJ alias disagrees with the canonical act")
    canonical["publisher_aliases"] = [{
        "publisher_id": publisher_id(alias["source_url"]),
        "source_url": alias["source_url"],
        "capture": alias["capture"],
    }]
    return [doc for doc in documents if doc is not alias]


def aliases_by_publisher_id(documents):
    return {alias["publisher_id"]: doc for doc in documents for alias in doc.get("publisher_aliases", [])}
