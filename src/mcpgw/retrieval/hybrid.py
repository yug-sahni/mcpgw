"""Hybrid retrieval by reciprocal rank fusion (RRF) of several retrievers."""

from __future__ import annotations

from collections.abc import Sequence

from mcpgw.contracts.retrieval import Item, RetrievalFilter, RetrievalResult, Retriever
from mcpgw.retrieval.base import check_k


class RRFRetriever:
    """score(tool) = sum over retrievers of weight / (constant + rank).

    Each retriever contributes its top ``depth`` items. If one retriever raises, the others are
    still fused and the result is marked ``degraded``; if all fail, the error is raised."""

    def __init__(
        self,
        retrievers: Sequence[Retriever],
        *,
        weights: Sequence[float] | None = None,
        constant: int = 60,
        depth: int = 100,
        name: str = "hybrid",
    ) -> None:
        if not retrievers:
            raise ValueError("RRF needs at least one retriever")
        weights = list(weights) if weights is not None else [1.0] * len(retrievers)
        if len(weights) != len(retrievers):
            raise ValueError("one weight is needed per retriever")
        self.name = name
        self.retrievers = list(retrievers)
        self.weights = weights
        self.constant = constant
        self.depth = depth

    def retrieve(
        self, query: str, k: int, filter: RetrievalFilter | None = None
    ) -> RetrievalResult:
        check_k(k)
        fused: dict[str, float] = {}
        timings: dict[str, float] = {}
        degraded = False
        errors: list[Exception] = []
        for retriever, weight in zip(self.retrievers, self.weights, strict=True):
            try:
                result = retriever.retrieve(query, max(self.depth, k), filter)
            except Exception as e:
                degraded = True
                errors.append(e)
                continue
            degraded = degraded or result.degraded
            timings.update(result.timings_ms)
            for item in result.items:
                fused[item.qualified_name] = fused.get(item.qualified_name, 0.0) + weight / (
                    self.constant + item.rank
                )
        if len(errors) == len(self.retrievers):
            raise errors[0]
        ordered = sorted(fused.items(), key=lambda kv: (-kv[1], kv[0]))[:k]
        items = [
            Item(tool_id=q, qualified_name=q, score=s, rank=i, source="rrf")
            for i, (q, s) in enumerate(ordered, start=1)
        ]
        return RetrievalResult(items=items, degraded=degraded, timings_ms=timings)
