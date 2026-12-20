"""Command-line interface (contract D). Errors map to the exit codes in ``contracts.errors``."""

from __future__ import annotations

import os
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import Annotated, Any

import anyio
import typer

from mcpgw.contracts.errors import ExitCode, GatewayError
from mcpgw.ingestion.models import ServerResult

app = typer.Typer(help="MCP Tool Retrieval Gateway", no_args_is_help=True)
snapshot_app = typer.Typer(help="Inspect stored snapshots.", no_args_is_help=True)
app.add_typer(snapshot_app, name="snapshot")

ConfigOpt = Annotated[
    Path | None,
    typer.Option("--config", "-c", help="Config file (default: $MCPGW_CONFIG or ./mcpgw.yaml)."),
]


def _fail(err: GatewayError) -> typer.Exit:
    typer.secho(f"error: {err.message}", err=True, fg=typer.colors.RED)
    return typer.Exit(err.exit_code)


def _print_server_results(results: Sequence[ServerResult]) -> None:
    for r in results:
        color = {"ok": typer.colors.GREEN, "failed": typer.colors.RED}.get(r.status)
        line = f"  {r.alias:<20} {r.status:<8} {len(r.records):>5} tools  {r.elapsed_s:6.2f}s"
        if r.info.name:
            line += f"  {r.info.name} {r.info.version or ''}".rstrip()
        typer.secho(line, fg=color)
        if r.error:
            typer.secho(f"      error: {r.error}", fg=typer.colors.RED)
        for w in r.warnings:
            typer.secho(f"      warning: {w}", fg=typer.colors.YELLOW)


@app.command()
def version() -> None:
    """Print the package version."""
    from mcpgw import __version__

    typer.echo(__version__)


@app.command()
def ingest(
    label: Annotated[str, typer.Option("--label", "-l", help="Unique snapshot label.")],
    config: ConfigOpt = None,
    strict: Annotated[
        bool, typer.Option("--strict", help="Fail (and write nothing) if any server fails.")
    ] = False,
    servers: Annotated[
        list[str] | None,
        typer.Option("--servers", "-s", help="Only ingest these aliases (repeatable)."),
    ] = None,
) -> None:
    """List tools from every upstream and store them as a new snapshot."""
    from mcpgw.config import load_config
    from mcpgw.ingestion.ingest import IngestFailed, run_ingest

    try:
        cfg = load_config(config)
        report = anyio.run(lambda: run_ingest(cfg, label, strict=strict, servers=servers or None))
    except IngestFailed as e:
        _print_server_results(e.results)
        raise _fail(e) from e
    except GatewayError as e:
        raise _fail(e) from e
    except KeyboardInterrupt:
        raise typer.Exit(ExitCode.INTERRUPTED) from None

    _print_server_results(report.results)

    snap = report.summary.snapshot
    partial = " (partial)" if snap.is_partial else ""
    typer.echo(
        f"snapshot {snap.label!r}{partial}: {snap.tool_count} tools, "
        f"{report.summary.new_versions} new versions"
    )
    typer.echo(f"exported {report.export_path} sha256={report.export['sha256']}")
    if report.diff is not None:
        d = report.diff
        typer.echo(
            f"diff vs previous: +{len(d.added)} -{len(d.removed)} ~{len(d.changed)} "
            f"?{len(d.unknown)} (unknown: tools of servers that did not succeed)"
        )


@snapshot_app.command("list")
def snapshot_list(config: ConfigOpt = None) -> None:
    """List snapshots, oldest first."""
    from mcpgw.config import load_config
    from mcpgw.registry import Registry

    try:
        cfg = load_config(config)
        with Registry(cfg.db_path) as reg:
            snaps = reg.list_snapshots()
    except GatewayError as e:
        raise _fail(e) from e
    if not snaps:
        typer.echo("no snapshots")
        return
    for s in snaps:
        partial = "partial" if s.is_partial else ""
        typer.echo(
            f"{s.snapshot_id:>4}  {s.label:<24} {s.created_at}  {s.tool_count:>5} tools  {partial}"
        )


index_app = typer.Typer(help="Build retrieval indexes.", no_args_is_help=True)
app.add_typer(index_app, name="index")

SnapshotOpt = Annotated[
    str,
    typer.Option(
        "--snapshot",
        "-s",
        help="Snapshot label (data/snapshots/<label>.jsonl) or a path to a snapshot JSONL file.",
    ),
]
RetrieverOpt = Annotated[
    str | None,
    typer.Option(
        "--retriever",
        "-r",
        help="random | bm25 | dense | hybrid (default: retrieval.retriever).",
    ),
]


def _load_for_retrieval(config: Path | None, snapshot: str) -> tuple[Any, list[Any]]:
    """Config (defaults if no file exists and none was named) and the snapshot's tools."""
    from mcpgw.config import load_config, parse_config
    from mcpgw.contracts.errors import ConfigError
    from mcpgw.contracts.records import read_snapshot

    if config is None and not Path("mcpgw.yaml").is_file() and "MCPGW_CONFIG" not in os.environ:
        cfg = parse_config({"config_version": 1}, base_dir=Path.cwd())
    else:
        cfg = load_config(config)
    path = Path(snapshot)
    if not path.is_file():
        path = cfg.data_dir / "snapshots" / f"{snapshot}.jsonl"
    if not path.is_file():
        raise ConfigError(f"snapshot not found: {snapshot!r} (looked for {path})")
    return cfg, read_snapshot(path)


@app.command()
def search(
    query: Annotated[str, typer.Argument(help="Natural-language request.")],
    snapshot: SnapshotOpt,
    k: Annotated[int | None, typer.Option("--k", "-k", help="Tools to return.")] = None,
    retriever: RetrieverOpt = None,
    servers: Annotated[
        list[str] | None, typer.Option("--server", help="Only these aliases (repeatable).")
    ] = None,
    config: ConfigOpt = None,
) -> None:
    """Rank the tools in a snapshot for a query."""
    from mcpgw.contracts.retrieval import RetrievalFilter
    from mcpgw.retrieval import build_retriever

    try:
        cfg, records = _load_for_retrieval(config, snapshot)
        top = k or cfg.retrieval.search.default_k
        if top > cfg.retrieval.search.max_k:
            raise typer.BadParameter(f"k must be at most {cfg.retrieval.search.max_k}")
        ret = build_retriever(cfg, records, kind=retriever)
        flt = RetrievalFilter(aliases=frozenset(servers)) if servers else None
        result = ret.retrieve(query, top, flt)
    except GatewayError as e:
        raise _fail(e) from e
    except (ValueError, ImportError) as e:
        typer.secho(f"error: {e}", err=True, fg=typer.colors.RED)
        raise typer.Exit(ExitCode.USAGE) from e
    if not result.items:
        typer.echo("no matching tools")
    for item in result.items:
        typer.echo(f"{item.rank:>3}  {item.score:8.4f}  {item.qualified_name}")
    timing = ", ".join(f"{name} {ms:.1f} ms" for name, ms in result.timings_ms.items())
    note = "  (degraded: a retriever failed)" if result.degraded else ""
    typer.secho(
        f"{ret.name}: {len(result.items)} of {len(records)} tools; {timing}{note}", dim=True
    )


@index_app.command("build")
def index_build(snapshot: SnapshotOpt, config: ConfigOpt = None) -> None:
    """Embed every tool in a snapshot with the configured model and cache the vectors."""
    from mcpgw.retrieval.build import default_encoder_factory
    from mcpgw.retrieval.dense import EmbeddingCache, embed_documents
    from mcpgw.retrieval.text import render_tool

    try:
        cfg, records = _load_for_retrieval(config, snapshot)
        ref = cfg.retrieval.embedding
        if ref is None:
            raise ValueError("retrieval.embedding is not set")
        texts = [render_tool(r, cfg.retrieval.text_repr) for r in records]
        encoder = default_encoder_factory(ref)
        matrix, new = embed_documents(encoder, texts, EmbeddingCache(cfg.index_dir / "embeddings"))
    except GatewayError as e:
        raise _fail(e) from e
    except (ValueError, ImportError) as e:
        typer.secho(f"error: {e}", err=True, fg=typer.colors.RED)
        raise typer.Exit(ExitCode.USAGE) from e
    typer.echo(
        f"{encoder.model_id}: {len(records)} tools, {new} newly embedded, "
        f"dimension {matrix.shape[1] if matrix.size else 0}"
    )


@app.command()
def serve(
    snapshot: SnapshotOpt,
    retriever: RetrieverOpt = None,
    transport: Annotated[
        str | None, typer.Option("--transport", "-t", help="stdio or http (default: config).")
    ] = None,
    port: Annotated[int | None, typer.Option(help="HTTP port (default: config).")] = None,
    config: ConfigOpt = None,
) -> None:
    """Run the gateway as an MCP server exposing search_tools and call_tool.

    Over HTTP it listens on gateway.host:gateway.port at gateway.mcp_path; set MCPGW_AUTH_TOKEN
    to require a bearer token (required for any address other than localhost)."""
    from mcpgw.gateway import Gateway, build_server
    from mcpgw.gateway.http import TOKEN_ENV, build_http_app, serve_http
    from mcpgw.retrieval import build_retriever

    try:
        cfg, records = _load_for_retrieval(config, snapshot)
        mode = transport or cfg.gateway.transport
        if mode not in ("stdio", "http"):
            raise ValueError("--transport must be stdio or http")
        ret = build_retriever(cfg, records, kind=retriever)
        server = build_server(Gateway(cfg, records, ret))
        token = os.environ.get(TOKEN_ENV) or None
        g = cfg.gateway
        if mode == "http":
            build_http_app(server, host=g.host, path=g.mcp_path, token=token)  # checks auth
    except GatewayError as e:
        raise _fail(e) from e
    except (ValueError, ImportError) as e:
        typer.secho(f"error: {e}", err=True, fg=typer.colors.RED)
        raise typer.Exit(ExitCode.USAGE) from e
    if mode == "http":
        url = f"http://{g.host}:{port or g.port}{g.mcp_path}"
        auth = "bearer token required" if token else "no authentication (localhost only)"
        typer.secho(
            f"mcpgw: serving {len(records)} tools with {ret.name} at {url}; {auth}", err=True
        )
        anyio.run(
            lambda: serve_http(
                server, host=g.host, port=port or g.port, path=g.mcp_path, token=token
            )
        )
        return
    # stdout carries the MCP protocol, so status goes to stderr.
    typer.secho(f"mcpgw: serving {len(records)} tools with {ret.name}", err=True, dim=True)
    server.run("stdio")


dataset_app = typer.Typer(help="Build the evaluation corpus and queries.", no_args_is_help=True)
eval_app = typer.Typer(help="Run experiments.", no_args_is_help=True)
app.add_typer(dataset_app, name="dataset")
app.add_typer(eval_app, name="eval")

CORPUS_DIR = Path("data/corpora")
DEFAULT_TOOLS = CORPUS_DIR / "livemcpbench-tools.jsonl"
DEFAULT_QUERIES = CORPUS_DIR / "livemcpbench-queries.jsonl"
ToolsOpt = Annotated[list[Path], typer.Option("--tools", help="Tool snapshot(s); repeatable.")]
QueriesOpt = Annotated[list[Path], typer.Option("--queries", help="Query file(s); repeatable.")]


def _csv_ints(text: str) -> list[int]:
    return [int(x) for x in text.split(",") if x.strip()]


def _load_eval_inputs(
    tools: Sequence[Path], queries: Sequence[Path], split: str
) -> tuple[list[Any], list[Any]]:
    from mcpgw.contracts.dataset import read_dataset
    from mcpgw.contracts.records import read_snapshot

    records = [r for p in tools for r in read_snapshot(p)]
    qs = [q for p in queries for q in read_dataset(p)]
    if split != "all":
        qs = [q for q in qs if q.split == split]
    if not qs:
        raise ValueError(f"no queries in split {split!r}")
    return records, qs


@dataset_app.command("livemcpbench")
def dataset_livemcpbench(
    source: Annotated[
        Path | None,
        typer.Option(help="Existing checkout; fetched at the pinned commit if omitted."),
    ] = None,
    out: Annotated[Path, typer.Option(help="Output folder.")] = CORPUS_DIR,
) -> None:
    """Build the offline corpus and gold queries from LiveMCPBench (ADR 0007)."""
    from mcpgw.dataset.livemcpbench import build_livemcpbench, fetch_livemcpbench

    src = source or fetch_livemcpbench(Path("data/external/LiveMCPBench"))
    report = build_livemcpbench(src, out)
    typer.echo(
        f"{report.tools} tools on {report.servers} servers, {report.queries} queries "
        f"(dev {report.manifest['splits']['dev']}, test {report.manifest['splits']['test']}); "
        f"dropped {len(report.dropped)} tasks naming tools not in the corpus"
    )


@dataset_app.command("leakage")
def dataset_leakage(
    tools: ToolsOpt = [DEFAULT_TOOLS],  # noqa: B006 - typer needs a literal default
    queries: QueriesOpt = [DEFAULT_QUERIES],  # noqa: B006
    sample: Annotated[int, typer.Option(help="Queries to look at (Q16 pilot: 30).")] = 30,
) -> None:
    """Query-to-tool lexical coverage, to choose dataset.leakage_threshold (Q16)."""
    from mcpgw.dataset.leakage import lexical_coverage
    from mcpgw.evaluation.stats import percentile

    records, qs = _load_eval_inputs(tools, queries, "all")
    by_name = {r.qualified_name: r for r in records}
    values = sorted((lexical_coverage(q, by_name), q.id, q.query) for q in qs[:sample])
    for cov, qid, text in values:
        typer.echo(f"{cov:5.2f}  {qid:<20} {text[:70]}")
    covs = [v[0] for v in values]
    typer.echo(
        f"n={len(covs)} median={percentile(covs, 50):.2f} p75={percentile(covs, 75):.2f} "
        f"p90={percentile(covs, 90):.2f}"
    )


@dataset_app.command("generate")
def dataset_generate(
    tools: ToolsOpt = [DEFAULT_TOOLS],  # noqa: B006
    single: Annotated[int, typer.Option(help="Tools to write 3 queries each for.")] = 30,
    multi: Annotated[int, typer.Option(help="Multi-tool requests.")] = 20,
    distractors: Annotated[int, typer.Option(help="Synthetic look-alike tools (Q6).")] = 100,
    out: Annotated[Path, typer.Option(help="Output folder.")] = CORPUS_DIR,
    config: ConfigOpt = None,
) -> None:
    """Write extra queries and distractor tools with the generator model (Groq, ADR 0003)."""
    from mcpgw.config import load_config, parse_config
    from mcpgw.contracts.dataset import write_dataset
    from mcpgw.contracts.records import read_snapshot, write_snapshot
    from mcpgw.dataset.generate import generate_distractors, generate_queries
    from mcpgw.dataset.split import assign_splits
    from mcpgw.llm import client_for_role

    cfg = (
        load_config(config)
        if config or Path("mcpgw.yaml").is_file()
        else parse_config({"config_version": 1}, base_dir=Path.cwd())
    )
    records = [r for p in tools for r in read_snapshot(p)]
    llm = client_for_role(cfg.llm, "generator")
    report = generate_queries(
        llm.generate,
        records,
        single_tools=single,
        multi_groups=multi,
        leakage_threshold=cfg.dataset.leakage_threshold,
    )
    qs = assign_splits(report.queries, dev_ratio=cfg.dataset.dev_ratio)
    out.mkdir(parents=True, exist_ok=True)
    write_dataset(qs, out / "generated-queries.jsonl")
    typer.echo(
        f"{len(qs)} queries ({report.rejected_leaky} rejected as leaky, "
        f"{report.unparsed_batches} unparsed batches)"
    )
    if distractors:
        synth = generate_distractors(llm.generate, records, count=distractors)
        write_snapshot(synth, out / "distractor-tools.jsonl")
        typer.echo(f"{len(synth)} distractor tools")
    typer.echo(f"generator requests: {llm.requests}, cached: {llm.cache_hits}")


@eval_app.command("retrieval")
def eval_retrieval(
    tools: ToolsOpt = [DEFAULT_TOOLS],  # noqa: B006
    queries: QueriesOpt = [DEFAULT_QUERIES],  # noqa: B006
    retrievers: Annotated[str, typer.Option(help="Comma-separated.")] = "random,bm25",
    k: Annotated[str, typer.Option(help="Comma-separated k values.")] = "5,8,10,20",
    sizes: Annotated[str, typer.Option(help="Candidate-set sizes; 'all' for every tool.")] = (
        "50,100,200,400,all"
    ),
    modes: Annotated[str, typer.Option(help="whole and/or step.")] = "whole,step",
    seeds: Annotated[str, typer.Option(help="Comma-separated seeds.")] = "1,2,3",
    split: Annotated[str, typer.Option(help="dev, test or all.")] = "all",
    name: Annotated[str, typer.Option(help="Report name.")] = "retrieval",
    out: Annotated[Path, typer.Option(help="Output folder.")] = Path("reports"),
    config: ConfigOpt = None,
) -> None:
    """Recall, all-found, MRR, tokens and latency per retriever, k, size and query mode."""
    from mcpgw.config import load_config, parse_config
    from mcpgw.evaluation import run_retrieval
    from mcpgw.evaluation.report import markdown_report
    from mcpgw.retrieval import build_retriever

    try:
        cfg = (
            load_config(config)
            if config or Path("mcpgw.yaml").is_file()
            else parse_config({"config_version": 1}, base_dir=Path.cwd())
        )
        records, qs = _load_eval_inputs(tools, queries, split)
        kinds = [r.strip() for r in retrievers.split(",") if r.strip()]
        factories = {kind: partial(build_retriever, cfg, records, kind=kind) for kind in kinds}
        size_list = [None if s.strip() == "all" else int(s) for s in sizes.split(",")]
        run = run_retrieval(
            records,
            qs,
            factories,
            ks=_csv_ints(k),
            sizes=size_list,
            modes=[m.strip() for m in modes.split(",")],  # type: ignore[misc]
            seeds=_csv_ints(seeds),
            resamples=cfg.evaluation.bootstrap_resamples,
        )
    except GatewayError as e:
        raise _fail(e) from e
    except (ValueError, ImportError) as e:
        typer.secho(f"error: {e}", err=True, fg=typer.colors.RED)
        raise typer.Exit(ExitCode.USAGE) from e
    out.mkdir(parents=True, exist_ok=True)
    run.write_csv(out / f"{name}.csv")
    run.write_per_query_csv(out / f"{name}-per-query.csv")
    notes = [f"Split: {split}. Tool files: {', '.join(p.name for p in tools)}."]
    report = markdown_report(run.rows, name, notes, per_query=run.per_query)
    try:
        from mcpgw.evaluation.charts import write_charts

        charts = write_charts(run.rows, out, name)
        report += "".join(f"\n![{c.stem}]({c.name})\n" for c in charts)
    except ImportError:
        charts = []
        typer.secho("charts skipped: run `uv sync --extra report` for matplotlib", err=True)
    (out / f"{name}.md").write_text(report, encoding="utf-8")
    typer.echo(
        f"wrote {out / name}.md, .csv and -per-query.csv ({len(run.rows)} rows)"
        + (f" and {len(charts)} charts" if charts else "")
    )


@eval_app.command("agent")
def eval_agent(
    tools: ToolsOpt = [DEFAULT_TOOLS],  # noqa: B006
    queries: QueriesOpt = [DEFAULT_QUERIES],  # noqa: B006
    setups: Annotated[
        str, typer.Option(help="all-tools and/or gateway-<retriever>, comma-separated.")
    ] = "all-tools,gateway-bm25",
    role: Annotated[str, typer.Option(help="agent or agent_check (ADR 0003).")] = "agent",
    split: Annotated[str, typer.Option(help="dev, test or all.")] = "test",
    limit: Annotated[int, typer.Option(help="At most this many tasks (0 = all).")] = 0,
    k: Annotated[int | None, typer.Option(help="Tools per search (default from config).")] = None,
    max_tools: Annotated[int, typer.Option(help="All-tools cap (ADR 0003 rule 5).")] = 800,
    name: Annotated[str, typer.Option(help="Result name.")] = "agent",
    out: Annotated[Path, typer.Option(help="Output folder.")] = Path("reports"),
    config: ConfigOpt = None,
) -> None:
    """End-to-end tasks with a free LLM agent; resumable (finished tasks are skipped)."""
    import json as _json

    from mcpgw.config import load_config, parse_config
    from mcpgw.evaluation.agent import TaskResult, run_task, summarise
    from mcpgw.gateway.selector import RetrieverSelector
    from mcpgw.llm import DailyLimitReached, client_for_role
    from mcpgw.retrieval import build_retriever

    cfg = (
        load_config(config)
        if config or Path("mcpgw.yaml").is_file()
        else parse_config({"config_version": 1}, base_dir=Path.cwd())
    )
    records, qs = _load_eval_inputs(tools, queries, split)
    if limit:
        qs = qs[:limit]
    if len(records) > max_tools:
        typer.secho(f"note: all-tools setup capped at {max_tools} tools", err=True)
    llm = client_for_role(cfg.llm, role)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{name}.jsonl"
    done: list[TaskResult] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                done.append(TaskResult(**_json.loads(line)))
    finished = {(r.setup, r.id) for r in done}
    try:
        with path.open("a", encoding="utf-8") as fh:
            for setup in [s.strip() for s in setups.split(",") if s.strip()]:
                selector = None
                if setup.startswith("gateway-"):
                    ret = build_retriever(cfg, records, kind=setup.removeprefix("gateway-"))
                    selector = RetrieverSelector(records, ret)
                elif setup != "all-tools":
                    raise ValueError(f"unknown setup {setup!r}")
                for q in qs:
                    if (setup, q.id) in finished:
                        continue
                    names = sorted(r.qualified_name for r in records)
                    cand = frozenset(names[:max_tools]) | {n for g in q.gold for n in g}
                    result = run_task(
                        llm,
                        q,
                        records,
                        setup=setup,
                        selector=selector,
                        candidates=cand,
                        k=k or cfg.retrieval.search.default_k,
                        max_turns=max(cfg.evaluation.max_turns, len(q.gold) + 3),
                    )
                    fh.write(result.to_json() + "\n")
                    fh.flush()
                    done.append(result)
                    typer.echo(f"{setup:<16} {q.id:<44} success={result.success} {result.stopped}")
    except DailyLimitReached as e:
        typer.secho(f"stopped: {e}. Rerun tomorrow to continue.", fg=typer.colors.YELLOW)
    (out / f"{name}.md").write_text(summarise(done), encoding="utf-8")
    typer.echo(f"requests: {llm.requests}, cached: {llm.cache_hits}; summary in {out / name}.md")


@dataset_app.command("expand")
def dataset_expand(
    tools: ToolsOpt = [DEFAULT_TOOLS],  # noqa: B006
    out: Annotated[Path, typer.Option(help="Expansion file.")] = CORPUS_DIR / "expansions.jsonl",
    config: ConfigOpt = None,
) -> None:
    """Write description expansions for every tool with the generator model (Q12)."""
    from mcpgw.config import load_config, parse_config
    from mcpgw.contracts.records import read_snapshot
    from mcpgw.llm import DailyLimitReached, client_for_role
    from mcpgw.retrieval.expansion import generate_expansions

    cfg = (
        load_config(config)
        if config or Path("mcpgw.yaml").is_file()
        else parse_config({"config_version": 1}, base_dir=Path.cwd())
    )
    records = [r for p in tools for r in read_snapshot(p)]
    llm = client_for_role(cfg.llm, "generator")
    try:
        done = generate_expansions(llm.generate, records, out)
    except DailyLimitReached as e:
        typer.secho(f"stopped: {e}. Rerun tomorrow to continue.", fg=typer.colors.YELLOW)
        return
    typer.echo(f"{len(done)} of {len(records)} tools expanded; requests {llm.requests}")
