"""Markdown summary of a retrieval run."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

from mcpgw.evaluation.runner import Row


def _avg(rows: Sequence[Row], attr: str) -> float:
    vals = [float(getattr(r, attr)) for r in rows]
    return sum(vals) / len(vals)


def _group(rows: Sequence[Row]) -> dict[tuple[str, str, int, int], list[Row]]:
    """Average over seeds."""
    out: dict[tuple[str, str, int, int], list[Row]] = defaultdict(list)
    for r in rows:
        out[(r.retriever, r.mode, r.k, r.size)].append(r)
    return out


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def markdown_report(rows: Sequence[Row], title: str, notes: Sequence[str] = ()) -> str:
    groups = _group(rows)
    full = max(r.size for r in rows)
    lines = [f"# {title}", ""]
    lines += [f"- {n}" for n in notes]
    queries = rows[0].queries if rows else 0
    lines += [
        f"- Queries: {queries}. Tools: {full}. Seeds averaged: "
        f"{len({r.seed for r in rows})}. Intervals: 95% bootstrap over queries (first seed).",
        "- Recall: share of needed tools found. All found: every needed tool found.",
        "- Tokens: estimated tokens of the tool definitions returned (about 4 characters each).",
        "",
        f"## All {full} tools",
        "",
        "| Retriever | Query | k | Recall | All found | Any found | MRR | Tokens | Saved | "
        "p95 ms |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for (ret, mode, k, size), rs in sorted(groups.items()):
        if size != full:
            continue
        first = rs[0]
        query = "per step" if mode == "step" else "whole request"
        lines.append(
            f"| {ret} | {query} | {k} | {pct(_avg(rs, 'recall'))} "
            f"({pct(first.recall_lo)} to {pct(first.recall_hi)}) | {pct(_avg(rs, 'all_found'))} | "
            f"{pct(_avg(rs, 'any_found'))} | {_avg(rs, 'mrr'):.3f} | {_avg(rs, 'tokens'):,.0f} | "
            f"{pct(_avg(rs, 'token_reduction'))} | {_avg(rs, 'latency_ms_p95'):.1f} |"
        )
    sizes = sorted({r.size for r in rows})
    if len(sizes) > 1:
        lines += ["", "## Recall as tools increase", ""]
        header = "| Retriever | Query | k | " + " | ".join(str(s) for s in sizes) + " |"
        lines += [header, "|---|---|---|" + "---|" * len(sizes)]
        keys = sorted({(r.retriever, r.mode, r.k) for r in rows})
        for ret, mode, k in keys:
            cells = []
            for s in sizes:
                found = groups.get((ret, mode, k, s))
                cells.append(pct(_avg(found, "recall")) if found else "")
            query = "per step" if mode == "step" else "whole"
            lines.append(f"| {ret} | {query} | {k} | " + " | ".join(cells) + " |")
    all_tok = _avg([r for r in rows if r.size == full], "all_tools_tokens")
    lines += [
        "",
        f"Sending all {full} tool definitions costs about {all_tok:,.0f} tokens per request.",
    ]
    return "\n".join(lines) + "\n"
