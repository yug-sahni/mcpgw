"""Okapi BM25 over rendered tool text (the lexical baseline)."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence

from mcpgw.contracts.records import ToolRecord
from mcpgw.contracts.retrieval import RetrievalFilter, RetrievalResult
from mcpgw.retrieval.base import allowed_mask, check_k, timed, top_k
from mcpgw.retrieval.expansion import with_expansion
from mcpgw.retrieval.text import TextRepr, render_tool, tokenize


class BM25Retriever:
    """BM25 with the usual defaults (k1=1.5, b=0.75) and the non-negative idf variant.

    Only tools with a positive score are returned, so fewer than ``k`` items is possible."""

    def __init__(
        self,
        records: Sequence[ToolRecord],
        *,
        text_repr: TextRepr = "name_desc",
        k1: float = 1.5,
        b: float = 0.75,
        expansions: Mapping[str, str] | None = None,
        name: str = "bm25",
    ) -> None:
        self.name = name
        self.records = list(records)
        self.k1, self.b = k1, b
        self._docs = [
            Counter(
                tokenize(with_expansion(render_tool(r, text_repr), r.qualified_name, expansions))
            )
            for r in self.records
        ]
        self._lengths = [sum(d.values()) for d in self._docs]
        n = len(self._docs)
        self._avg_len = (sum(self._lengths) / n) if n else 0.0
        df: Counter[str] = Counter()
        for d in self._docs:
            df.update(d.keys())
        self._idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def score(self, query: str) -> list[float]:
        terms = [t for t in dict.fromkeys(tokenize(query)) if t in self._idf]
        scores = []
        for doc, length in zip(self._docs, self._lengths, strict=True):
            s = 0.0
            norm = self.k1 * (1 - self.b + self.b * length / self._avg_len) if self._avg_len else 0
            for t in terms:
                tf = doc.get(t, 0)
                if tf:
                    s += self._idf[t] * tf * (self.k1 + 1) / (tf + norm)
            scores.append(s)
        return scores

    def retrieve(
        self, query: str, k: int, filter: RetrievalFilter | None = None
    ) -> RetrievalResult:
        check_k(k)
        timings: dict[str, float] = {}
        with timed(timings, "bm25"):
            mask = allowed_mask(self.records, filter)
            scored = [
                (r, s)
                for r, s, ok in zip(self.records, self.score(query), mask, strict=True)
                if ok and s > 0
            ]
            items = top_k(scored, k, self.name)
        return RetrievalResult(items=items, timings_ms=timings)
