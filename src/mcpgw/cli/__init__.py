"""Command-line interface (contract D). Errors map to the exit codes in ``contracts.errors``."""

from __future__ import annotations

import os
from collections.abc import Sequence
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
    config: ConfigOpt = None,
) -> None:
    """Run the gateway as an MCP server over stdio, exposing search_tools and call_tool."""
    from mcpgw.gateway import Gateway, build_server
    from mcpgw.retrieval import build_retriever

    try:
        cfg, records = _load_for_retrieval(config, snapshot)
        if cfg.gateway.transport != "stdio":
            raise ValueError("only gateway.transport: stdio is implemented so far")
        ret = build_retriever(cfg, records, kind=retriever)
        server = build_server(Gateway(cfg, records, ret))
    except GatewayError as e:
        raise _fail(e) from e
    except (ValueError, ImportError) as e:
        typer.secho(f"error: {e}", err=True, fg=typer.colors.RED)
        raise typer.Exit(ExitCode.USAGE) from e
    # stdout carries the MCP protocol, so status goes to stderr.
    typer.secho(f"mcpgw: serving {len(records)} tools with {ret.name}", err=True, dim=True)
    server.run("stdio")
