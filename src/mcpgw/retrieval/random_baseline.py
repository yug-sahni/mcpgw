"""Random ranking: the floor every other retriever must beat."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from mcpgw.contracts.records import ToolRecord
from mcpgw.contracts.retrieval import RetrievalFilter, RetrievalResult
from mcpgw.retrieval.base import allowed_mask, check_k, top_k


class RandomRetriever:
    """Deterministic for a given seed and query, so runs can be repeated exactly."""

    def __init__(self, records: Sequence[ToolRecord], *, seed: int = 1) -> None:
        self.name = "random"
        self.records = list(records)
        self.seed = seed

    def _score(self, query: str, qualified_name: str) -> float:
        digest = hashlib.sha256(f"{self.seed}\0{query}\0{qualified_name}".encode()).digest()
        return int.from_bytes(digest[:8], "big") / 2**64

    def retrieve(
        self, query: str, k: int, filter: RetrievalFilter | None = None
    ) -> RetrievalResult:
        check_k(k)
        mask = allowed_mask(self.records, filter)
        scored = [
            (r, self._score(query, r.qualified_name))
            for r, ok in zip(self.records, mask, strict=True)
            if ok
        ]
        return RetrievalResult(items=top_k(scored, k, self.name))
