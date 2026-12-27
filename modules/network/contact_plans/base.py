"""Format-independent contact-plan reader contract."""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum, auto
from pathlib import Path

from modules.domain import ContactSnapshot


class ContactPlanFormat(Enum):
    JSON = auto()
    ION = auto()


class ContactPlanReader(ABC):
    """Normalize one external contact-plan format into immutable snapshots."""

    format: ContactPlanFormat

    def read(self, path: str | Path) -> tuple[ContactSnapshot, ...]:
        source = Path(path).expanduser()
        return self.parse(source.read_text(encoding="utf-8-sig"))

    @abstractmethod
    def parse(self, text: str) -> tuple[ContactSnapshot, ...]:
        """Parse and validate contact-plan text without changing the source."""
        raise NotImplementedError
