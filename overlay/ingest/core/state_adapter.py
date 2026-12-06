"""Common ingestion boundary for official state inventories and their act captures."""
from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Protocol

from .runner import InventoryResult

Act = dict[str, Any]


@dataclass(frozen=True)
class StateCapture:
    act: Act
    url: str
    content: bytes
    fetched_at: str

    @property
    def sha256(self) -> str:
        return sha256(self.content).hexdigest()


class StateAdapter(Protocol):
    def inventory(self) -> InventoryResult: ...
    def fetch(self, act: Act) -> StateCapture: ...
    def parse(self, capture: StateCapture) -> Act: ...
    def status(self, act: Act) -> str: ...
