"""Markdown summary of a retrieval run."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from mcpgw.evaluation.runner import Row
from mcpgw.evaluation.stats import paired_test

FACTORS = {
    "vagueness": ("Query vagueness", ["named", "action", "goal"]),
    "tools_needed": ("Tools the request needs", ["1", "2-3", "4+"]),
    "source": ("Query source", ["livemcpbench", "generated"]),
}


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


def markdown_report(
    rows: Sequence[Row],
    title: str,
    notes: Sequence[str] = (),
    per_query: Sequence[Mapping[str, Any]] = (),
    focus_k: int = 8,
) -> str:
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
    full_rows = [r for r in rows if r.size == full]
    confusion = [r for r in full_rows if not math.isnan(r.decoy_confusion)]
    if confusion:
        lines += [
            "",
            "## Near-duplicate distractors",
            "",
            "Share of needed tools whose look-alike decoy is ranked above the real tool "
            "(lower is better).",
            "",
            "| Retriever | Query | k | Decoy ranked above the real tool |",
            "|---|---|---|---|",
        ]
        for (ret, mode, k, _), rs in sorted(_group(confusion).items()):
            query = "per step" if mode == "step" else "whole request"
            lines.append(f"| {ret} | {query} | {k} | {pct(_avg(rs, 'decoy_confusion'))} |")
    if per_query:
        lines += factor_tables(per_query, full, focus_k)
        lines += paired_tables(per_query, full, focus_k)
    all_tok = _avg(full_rows, "all_tools_tokens")
    lines += [
        "",
        f"Sending all {full} tool definitions costs about {all_tok:,.0f} tokens per request.",
    ]
    return "\n".join(lines) + "\n"


def _pick_k(per_query: Sequence[Mapping[str, Any]], focus_k: int) -> int:
    ks = sorted({int(r["k"]) for r in per_query})
    return focus_k if focus_k in ks else min(ks, key=lambda k: abs(k - focus_k))


def factor_tables(per_query: Sequence[Mapping[str, Any]], full: int, focus_k: int) -> list[str]:
    """Recall at one k over all tools, split by each factor (averaged over seeds)."""
    k = _pick_k(per_query, focus_k)
    rows = [r for r in per_query if int(r["size"]) == full and int(r["k"]) == k]
    lines = ["", f"## Recall by factor (all {full} tools, k={k})"]
    setups = sorted({(r["retriever"], r["mode"]) for r in rows})
    for attr, (label, order) in FACTORS.items():
        present = [v for v in order if any(r[attr] == v for r in rows)]
        if len(present) < 2:
            continue
        counts = {v: len({r["id"] for r in rows if r[attr] == v}) for v in present}
        header = " | ".join(f"{v} (n={counts[v]})" for v in present)
        lines += ["", f"### {label}", "", f"| Retriever | Query | {header} |"]
        lines.append("|---|---|" + "---|" * len(present))
        for ret, mode in setups:
            cells = []
            for v in present:
                vals = [
                    float(r["recall"])
                    for r in rows
                    if r["retriever"] == ret and r["mode"] == mode and r[attr] == v
                ]
                cells.append(pct(sum(vals) / len(vals)) if vals else "")
            query = "per step" if mode == "step" else "whole"
            lines.append(f"| {ret} | {query} | " + " | ".join(cells) + " |")
    if len(lines) == 2:
        lines.append("")
        lines.append("All queries share the same vagueness, tool count and source in this run.")
    return lines


def comparison_pairs(names: Sequence[str]) -> list[tuple[str, str]]:
    """Each method against BM25, each ``+exp`` method against the same method without it, and
    BM25 against random."""
    pairs: list[tuple[str, str]] = []
    if "bm25" in names:
        pairs += [(n, "bm25") for n in names if n not in ("bm25", "random")]
    pairs += [(n, n.removesuffix("+exp")) for n in names if n.endswith("+exp")]
    if "bm25" in names and "random" in names:
        pairs.append(("bm25", "random"))
    return [p for p in dict.fromkeys(pairs) if p[1] in names and p[0] != p[1]]


def paired_tables(per_query: Sequence[Mapping[str, Any]], full: int, focus_k: int) -> list[str]:
    """Per-query paired differences in recall (first seed, all tools, one k)."""
    k = _pick_k(per_query, focus_k)
    seed = min(int(r["seed"]) for r in per_query)
    rows = [
        r
        for r in per_query
        if int(r["size"]) == full and int(r["k"]) == k and int(r["seed"]) == seed
    ]
    pairs = comparison_pairs(sorted({str(r["retriever"]) for r in rows}))
    if not pairs:
        return []
    recall: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
    for r in rows:
        recall[(str(r["retriever"]), str(r["mode"]))][str(r["id"])] = float(r["recall"])
    lines = [
        "",
        f"## Paired comparisons (all {full} tools, k={k})",
        "",
        "Difference in recall on the same queries, with a 95% bootstrap interval and a "
        "two-sided sign-flip permutation p-value.",
        "",
        "| Comparison | Query | Difference | 95% interval | p |",
        "|---|---|---|---|---|",
    ]
    for mode in sorted({str(r["mode"]) for r in rows}):
        for a, b in pairs:
            ra, rb = recall.get((a, mode)), recall.get((b, mode))
            if not ra or not rb:
                continue
            ids = sorted(set(ra) & set(rb))
            diff, lo, hi, p = paired_test([ra[i] for i in ids], [rb[i] for i in ids], seed=seed)
            query = "per step" if mode == "step" else "whole"
            lines.append(
                f"| {a} vs {b} | {query} | {100 * diff:+.1f} pts | "
                f"{100 * lo:+.1f} to {100 * hi:+.1f} | {fmt_p(p)} |"
            )
    for name in sorted({str(r["retriever"]) for r in rows}):
        rs, rw = recall.get((name, "step")), recall.get((name, "whole"))
        if not rs or not rw or name == "random":
            continue
        ids = sorted(set(rs) & set(rw))
        diff, lo, hi, p = paired_test([rs[i] for i in ids], [rw[i] for i in ids], seed=seed)
        lines.append(
            f"| per step vs whole ({name}) | both | {100 * diff:+.1f} pts | "
            f"{100 * lo:+.1f} to {100 * hi:+.1f} | {fmt_p(p)} |"
        )
    return lines


def fmt_p(p: float) -> str:
    return "<0.001" if p < 0.001 else f"{p:.3f}"
