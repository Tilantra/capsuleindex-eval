"""Adapter interface (plan §6). Every system under test implements this so the
orchestrator can treat them uniformly: build an index once, persist it, then
answer many queries against it without re-ingesting."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable


@dataclass
class Doc:
    name: str
    text: str
    path: Path | None = None


@dataclass
class IngestStats:
    system: str
    n_docs: int
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    dollars: float = 0.0
    extra: dict = field(default_factory=dict)


@runtime_checkable
class Adapter(Protocol):
    """All methods are `async def`, even ones that do purely local/sync work
    (e.g. VectorAdapter) -- CapsuleIndex's pipeline is natively async (Mongo
    via motor, PageIndex over httpx), so a uniform async interface lets the
    orchestrator `await` every adapter the same way instead of branching."""
    name: str

    async def ingest(self, corpus: list[Doc]) -> IngestStats:
        """Build the system's index/memory over `corpus`. Called once per run
        unless load() finds a persisted index."""
        ...

    async def retrieve(self, query: str, k: int = 6) -> list[str]:
        """Return retrieved contexts (chunks/passages), NOT a synthesized
        answer -- the harness generates the answer with the shared model."""
        ...

    async def persist(self) -> None:
        """Write the built index to disk/DB so a later run can load() it."""
        ...

    async def load(self) -> bool:
        """Try to load a previously persisted index. Return True on success."""
        ...

    async def ingested_names(self) -> set[str]:
        """Doc names already covered by the loaded/ingested index, so the
        orchestrator can diff against a larger requested corpus and ingest()
        only the delta instead of redoing already-ingested docs."""
        ...

    async def teardown(self) -> None:
        """Best-effort cleanup of any bench-isolated state (DB rows, temp files)."""
        ...
