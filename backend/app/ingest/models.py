from dataclasses import dataclass, field

from app.core.models import Holding, Lot


class IngestError(ValueError):
    """The upload can't be read. ``details`` lists each problem found."""

    def __init__(self, message: str, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.details = details or []


@dataclass(frozen=True)
class Parsed:
    holdings: list[Holding]
    warnings: list[str] = field(default_factory=list)
    lots: list[Lot] = field(default_factory=list)
