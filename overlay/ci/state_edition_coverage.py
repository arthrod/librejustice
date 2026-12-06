"""Measure historical edition claims while streaming donor rows."""
from collections import Counter
import hashlib

from overlay.ci.full_content import content_gap


class EditionCoverage:
    def __init__(self, inventory: dict[str, str], baseline_full: set[str]):
        if baseline_full - inventory.keys():
            raise ValueError("Baseline contains unknown official ALESP identifiers")
        self.inventory = inventory
        self.baseline_full = baseline_full
        self.seen = set()
        self.full = set()
        self.metadata = Counter()

    def observe(self, key: str, row: dict) -> None:
        if key not in self.inventory or key in self.seen:
            raise ValueError(f"Unknown or duplicate official ALESP identifier {key!r}")
        if str(row.get("id_norma", "")) != key:
            raise ValueError(f"Publisher ID mismatch for {key!r}")
        self.seen.add(key)
        reason = content_gap(row)
        if reason is None:
            self.full.add(key)
        elif reason == "metadata_only":
            self.metadata[self.inventory[key]] += 1

    def result(self) -> dict:
        tier = self.inventory.__getitem__
        totals = Counter(self.inventory.values())
        full = Counter(map(tier, self.full))
        gained = self.full - self.baseline_full
        lost = self.baseline_full - self.full
        gains, losses = Counter(map(tier, gained)), Counter(map(tier, lost))
        a_gains = sorted((k for k in gained if tier(k) == "A"), key=int)
        a_losses = sorted((k for k in lost if tier(k) == "A"), key=int)
        # Missing publisher IDs and unusable full-text claims both belong in failed.
        return {
            "rows": len(self.seen),
            "tiers": {
                t: {"inventory": n, "full_text": full[t], "metadata_only": self.metadata[t],
                    "failed": n - full[t] - self.metadata[t]}
                for t, n in sorted(totals.items())
            },
            "full_text_gains": {t: gains[t] for t in sorted(totals)},
            "full_text_losses": {t: losses[t] for t in sorted(totals)},
            "tier_a_full_text_gain_ids": a_gains,
            "tier_a_full_text_loss_ids_sha256": hashlib.sha256(
                "".join(k + "\n" for k in a_losses).encode("ascii")
            ).hexdigest(),
        }
