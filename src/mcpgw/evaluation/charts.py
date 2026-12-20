"""Static charts for the retrieval report (needs the ``report`` extra: matplotlib).

Two figures:
- ``<name>-scale.png``: recall at k=8 as the number of available tools grows, one panel per
  query mode (small multiples share one y-axis scale instead of overlaying two measures).
- ``<name>-tradeoff.png``: tool tokens sent against recall over all tools, one line per
  retriever through its k values, per-step search.

Colours follow the retriever, never its rank, so a method keeps its colour in every figure.
Lines are labelled directly at their ends, so identity never depends on colour alone.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from mcpgw.evaluation.runner import Row

SURFACE = "#ffffff"
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"
BASELINE = "#9c9c9c"  # random: a reference floor, not a competing method
SLOTS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]
ORDER = ["bm25", "dense", "hybrid", "bm25+exp", "dense+exp", "hybrid+exp"]


def colour(name: str) -> str:
    if name == "random":
        return BASELINE
    if name in ORDER:
        return SLOTS[ORDER.index(name)]
    return SLOTS[(len(ORDER) + hash(name)) % len(SLOTS)]


def _style(ax: object) -> None:
    ax.set_facecolor(SURFACE)  # type: ignore[attr-defined]
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)  # type: ignore[attr-defined]
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)  # type: ignore[attr-defined]
    ax.tick_params(colors=TEXT_2, labelsize=9)  # type: ignore[attr-defined]
    ax.grid(axis="y", color=GRID, linewidth=0.8)  # type: ignore[attr-defined]
    ax.set_axisbelow(True)  # type: ignore[attr-defined]


def _label_ends(ax: object, ends: list[tuple[float, float, str, str]], x_pad: float) -> None:
    """Direct labels at line ends, nudged apart vertically so they never overlap."""
    ends = sorted(ends, key=lambda e: e[1])
    placed: list[float] = []
    for x, y, text, _ in ends:
        y_text = y
        if placed and y_text - placed[-1] < 0.045:
            y_text = placed[-1] + 0.045
        placed.append(y_text)
        ax.annotate(  # type: ignore[attr-defined]
            text,
            (x, y),
            xytext=(x + x_pad, y_text),
            color=TEXT,
            fontsize=9,
            va="center",
            annotation_clip=False,
        )


def _means(rows: Sequence[Row]) -> dict[tuple[str, str, int, int], tuple[float, float]]:
    acc: dict[tuple[str, str, int, int], list[Row]] = defaultdict(list)
    for r in rows:
        acc[(r.retriever, r.mode, r.k, r.size)].append(r)
    return {
        key: (sum(r.recall for r in rs) / len(rs), sum(r.tokens for r in rs) / len(rs))
        for key, rs in acc.items()
    }


def write_charts(rows: Sequence[Row], out_dir: Path, name: str, focus_k: int = 8) -> list[Path]:
    """Write the figures that the run's rows support; returns the paths written."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.family": "DejaVu Sans", "figure.facecolor": SURFACE})
    means = _means(rows)
    retrievers = sorted({r.retriever for r in rows}, key=lambda n: (n != "random", n))
    modes = [m for m in ("whole", "step") if any(r.mode == m for r in rows)]
    sizes = sorted({r.size for r in rows})
    ks = sorted({r.k for r in rows})
    k = focus_k if focus_k in ks else min(ks, key=lambda v: abs(v - focus_k))
    written: list[Path] = []

    if len(sizes) > 1:
        fig, axes = plt.subplots(1, len(modes), figsize=(5.2 * len(modes), 3.8), sharey=True)
        axes = axes if len(modes) > 1 else [axes]
        for ax, mode in zip(axes, modes, strict=True):
            _style(ax)
            ends = []
            for ret in retrievers:
                pts = [
                    (s, means[(ret, mode, k, s)][0]) for s in sizes if (ret, mode, k, s) in means
                ]
                if not pts:
                    continue
                xs, ys = zip(*pts, strict=True)
                dashed = ret == "random"
                ax.plot(
                    xs,
                    ys,
                    color=colour(ret),
                    linewidth=2,
                    linestyle="--" if dashed else "-",
                    marker="o",
                    markersize=5,
                    markeredgecolor=SURFACE,
                    markeredgewidth=1.5,
                )
                ends.append((xs[-1], ys[-1], ret, colour(ret)))
            _label_ends(ax, ends, x_pad=(sizes[-1] - sizes[0]) * 0.03)
            title = "Searching once per step" if mode == "step" else "One search per request"
            ax.set_title(title, color=TEXT, fontsize=11, loc="left")
            ax.set_xlabel("Tools available", color=TEXT_2, fontsize=9)
            ax.set_ylim(0, 1)
            ax.set_xlim(sizes[0] - 10, sizes[-1] * 1.18)
            ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
        axes[0].set_ylabel(f"Needed tools found (k={k})", color=TEXT_2, fontsize=9)
        fig.tight_layout()
        path = out_dir / f"{name}-scale.png"
        fig.savefig(path, dpi=160)
        plt.close(fig)
        written.append(path)

    full = sizes[-1]
    mode = "step" if "step" in modes else modes[0]
    if len(ks) > 1:
        fig, ax = plt.subplots(figsize=(6.4, 4.0))
        _style(ax)
        ends = []
        for ret in retrievers:
            trade = sorted(
                (means[(ret, mode, kk, full)][1], means[(ret, mode, kk, full)][0], kk)
                for kk in ks
                if (ret, mode, kk, full) in means
            )
            if not trade:
                continue
            txs = [t[0] for t in trade]
            tys = [t[1] for t in trade]
            ax.plot(
                txs,
                tys,
                color=colour(ret),
                linewidth=2,
                linestyle="--" if ret == "random" else "-",
                marker="o",
                markersize=5,
                markeredgecolor=SURFACE,
                markeredgewidth=1.5,
            )
            if ret == retrievers[-1]:
                for x, y, kk in trade:
                    ax.annotate(
                        f"k={kk}",
                        (x, y),
                        xytext=(0, -14),
                        textcoords="offset points",
                        ha="center",
                        color=TEXT_2,
                        fontsize=8,
                    )
            ends.append((txs[-1], tys[-1], ret, colour(ret)))
        max_x = max(e[0] for e in ends)
        _label_ends(ax, ends, x_pad=max_x * 0.02)
        ax.set_xlim(0, max_x * 1.2)
        ax.set_ylim(0, 1)
        ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
        ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
        ax.set_xlabel(
            "Tool-definition tokens sent per request (estimated)", color=TEXT_2, fontsize=9
        )
        ax.set_ylabel("Needed tools found", color=TEXT_2, fontsize=9)
        query = "searching once per step" if mode == "step" else "one search per request"
        ax.set_title(
            f"Tokens against recall, all {full} tools, {query}", color=TEXT, fontsize=11, loc="left"
        )
        fig.tight_layout()
        path = out_dir / f"{name}-tradeoff.png"
        fig.savefig(path, dpi=160)
        plt.close(fig)
        written.append(path)
    return written
