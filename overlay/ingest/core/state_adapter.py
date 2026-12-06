"""Common ingestion boundary for official state inventories and their act captures."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from .runner import InventoryResult

STATE_USER_AGENT = "JusticaLivre/1.0 (+https://github.com/arthrod/librejustice/issues)"

Act = dict[str, Any]


@dataclass(frozen=True)
class StateCapture:
    act: Act
    url: str
    content: bytes
    fetched_at: str
    dependencies: tuple[StateCapture, ...] = ()

    @property
    def sha256(self) -> str:
        return sha256(self.content).hexdigest()


class StateAdapter(Protocol):
    def inventory(self) -> InventoryResult: ...
    def fetch(self, act: Act) -> StateCapture: ...
    def parse(self, capture: StateCapture) -> Act: ...
    def status(self, act: Act) -> str: ...
