"""Run retrievers over a query set and aggregate the metrics.

One retrieval per query (or per step) at the largest k; smaller k values are prefixes of that
ranking, which holds for every retriever here because ties are broken deterministically.
Per-query scores are kept with each query's attributes, so results can be broken down by
vagueness, number of needed tools and source (see ``report``).
"""

from __future__ import annotations

import csv
import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from mcpgw.contracts.dataset import QueryRecord
from mcpgw.contracts.records import ToolRecord
from mcpgw.contracts.retrieval import RetrievalFilter, Retriever
from mcpgw.evaluation.candidates import candidate_set
from mcpgw.evaluation.metrics import QueryScore, decoy_map, score_query, tool_tokens
from mcpgw.evaluation.stats import bootstrap_ci, mean, percentile

Mode = Literal["whole", "step"]


@dataclass(frozen=True)
class Row:
    """Aggregated result for one setup. ``*_lo``/``*_hi`` are 95% bootstrap intervals."""

    retriever: str
    mode: str
    k: int
    size: int
    seed: int
    queries: int
    recall: float
    recall_lo: float
    recall_hi: float
    all_found: float
    all_found_lo: float
    all_found_hi: float
    any_found: float
    mrr: float
    tokens: float  # mean estimated tokens of the returned definitions
    all_tools_tokens: float  # mean estimated tokens if every candidate tool were sent
    token_reduction: float  # 1 - tokens / all_tools_tokens
    decoy_confusion: float  # NaN when no gold tool has a decoy in the corpus
    latency_ms_mean: float
    latency_ms_p95: float


def query_attributes(q: QueryRecord) -> dict[str, str]:
    """The factors the research statement asks about, for grouping per-query results."""
    source = next((t.split(":", 1)[1] for t in q.tags if t.startswith("source:")), "unknown")
    n = len(q.gold)
    return {
        "vagueness": q.vagueness,
        "tools_needed": "1" if n == 1 else "2-3" if n <= 3 else "4+",
        "source": source,
        "split": q.split or "",
    }


@dataclass
class RetrievalRun:
    rows: list[Row] = field(default_factory=list)
    per_query: list[dict[str, Any]] = field(default_factory=list)

    def write_csv(self, path: Path) -> None:
        _write(path, [_rounded(asdict(r)) for r in self.rows], list(Row.__dataclass_fields__))

    def write_per_query_csv(self, path: Path) -> None:
        if self.per_query:
            _write(path, [_rounded(r) for r in self.per_query], list(self.per_query[0]))


def _rounded(row: dict[str, Any]) -> dict[str, Any]:
    return {k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()}


def _write(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def run_retrieval(
    records: Sequence[ToolRecord],
    queries: Sequence[QueryRecord],
    retrievers: Mapping[str, Callable[[], Retriever]],
    *,
    ks: Sequence[int] = (5, 8, 10, 20),
    sizes: Sequence[int | None] = (None,),
    modes: Sequence[Mode] = ("whole", "step"),
    seeds: Sequence[int] = (1,),
    resamples: int = 1000,
) -> RetrievalRun:
    """``retrievers`` maps a name to a factory, so each model is built once per run."""
    token_of = {r.qualified_name: tool_tokens(r) for r in records}
    names = sorted(token_of)
    decoys = decoy_map(records)
    max_k = max(ks)
    run = RetrievalRun()
    attrs = {q.id: query_attributes(q) for q in queries}
    for name, factory in retrievers.items():
        retriever = factory()
        for mode in modes:
            for size in sizes:
                for seed in seeds:
                    per_k: dict[int, list[tuple[QueryRecord, QueryScore]]] = {k: [] for k in ks}
                    latencies: list[float] = []
                    all_tokens: list[int] = []
                    for q in queries:
                        cand = candidate_set(q, names, size, seed, decoys)
                        flt = None if len(cand) == len(names) else RetrievalFilter(tool_ids=cand)
                        texts = q.steps if mode == "step" and q.steps else [q.query]
                        rankings: list[list[str]] = []
                        for text in texts:
                            start = time.perf_counter()
                            res = retriever.retrieve(text, max_k, flt)
                            latencies.append((time.perf_counter() - start) * 1000)
                            rankings.append([i.qualified_name for i in res.items])
                        all_tokens.append(sum(token_of[c] for c in cand))
                        for k in ks:
                            ranked = [qn for r in rankings for qn in r[:k]]
                            per_k[k].append((q, score_query(q.gold, ranked, token_of, decoys)))
                    n_tools = len(names) if size is None else min(size, len(names))
                    mean_all = mean([float(t) for t in all_tokens])
                    for k in ks:
                        scores = [s for _, s in per_k[k]]
                        rec = [s.recall for s in scores]
                        allf = [float(s.all_found) for s in scores]
                        toks = mean([float(s.tokens) for s in scores])
                        conf = [s.decoy_confusion for s in scores if s.decoy_confusion is not None]
                        r_lo, r_hi = bootstrap_ci(rec, resamples, seed)
                        a_lo, a_hi = bootstrap_ci(allf, resamples, seed)
                        run.rows.append(
                            Row(
                                retriever=name,
                                mode=mode,
                                k=k,
                                size=n_tools,
                                seed=seed,
                                queries=len(scores),
                                recall=mean(rec),
                                recall_lo=r_lo,
                                recall_hi=r_hi,
                                all_found=mean(allf),
                                all_found_lo=a_lo,
                                all_found_hi=a_hi,
                                any_found=mean([float(s.any_found) for s in scores]),
                                mrr=mean([s.rr for s in scores]),
                                tokens=toks,
                                all_tools_tokens=mean_all,
                                token_reduction=1 - toks / mean_all if mean_all else 0.0,
                                decoy_confusion=mean(conf) if conf else math.nan,
                                latency_ms_mean=mean(latencies),
                                latency_ms_p95=percentile(latencies, 95),
                            )
                        )
                        for q, s in per_k[k]:
                            run.per_query.append(
                                {
                                    "retriever": name,
                                    "mode": mode,
                                    "k": k,
                                    "size": n_tools,
                                    "seed": seed,
                                    "id": q.id,
                                    **attrs[q.id],
                                    **asdict(s),
                                }
                            )
    return run
