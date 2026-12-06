"""Normalize only explicit status labels observed on ALERJ's official act and index pages."""
def verified(label):
    return {"em vigor": "in_force", "revogado": "revoked", "revogada": "revoked"}.get(
        (label or "").strip().casefold(), "unknown")


def evidence(receipt, field, label):
    return {"source_url": receipt["url"], "sha256": receipt["sha256"], "field": field, "value": label}
