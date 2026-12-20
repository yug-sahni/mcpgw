from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from mcpgw.cli import app
from mcpgw.config import ModelRef, parse_config
from mcpgw.contracts.errors import ExitCode
from mcpgw.contracts.records import ToolRecord
from mcpgw.retrieval import build_retriever

from .conftest import FIXTURE, HashingEncoder

runner = CliRunner()


def test_build_each_kind(tmp_path: Path, records: list[ToolRecord]) -> None:
    cfg = parse_config({"config_version": 1}, base_dir=tmp_path, env={})
    seen: list[str] = []

    def factory(ref: ModelRef) -> HashingEncoder:
        seen.append(ref.model)
        return HashingEncoder()

    for kind in ("random", "bm25", "dense", "hybrid"):
        r = build_retriever(cfg, records, kind=kind, encoder_factory=factory)
        assert r.name == kind
        assert r.retrieve("read a file", 2).items
    assert seen == ["BAAI/bge-m3", "BAAI/bge-m3"]
    assert (tmp_path / "indexes" / "embeddings").is_dir()


def test_build_rejects_unbuilt_kind(tmp_path: Path, records: list[ToolRecord]) -> None:
    cfg = parse_config({"config_version": 1}, base_dir=tmp_path, env={})
    with pytest.raises(ValueError, match="not built yet"):
        build_retriever(cfg, records, kind="hybrid_rerank")


def _config(tmp_path: Path) -> Path:
    p = tmp_path / "mcpgw.yaml"
    p.write_text(yaml.safe_dump({"config_version": 1}), encoding="utf-8")
    return p


def test_cli_search_bm25(tmp_path: Path) -> None:
    res = runner.invoke(
        app,
        [
            "search",
            "show recent commits",
            "-s",
            str(FIXTURE),
            "-r",
            "bm25",
            "-k",
            "2",
            "-c",
            str(_config(tmp_path)),
        ],
    )
    assert res.exit_code == 0, res.output
    first = res.output.splitlines()[0]
    assert first.split()[0] == "1" and first.endswith("git__log")


def test_cli_search_by_label(tmp_path: Path) -> None:
    snaps = tmp_path / "data" / "snapshots"
    snaps.mkdir(parents=True)
    (snaps / "s1.jsonl").write_bytes(FIXTURE.read_bytes())
    res = runner.invoke(
        app, ["search", "read a file", "-s", "s1", "-r", "bm25", "-c", str(_config(tmp_path))]
    )
    assert res.exit_code == 0 and "fs__read_file" in res.output


def test_cli_search_server_filter(tmp_path: Path) -> None:
    res = runner.invoke(
        app,
        [
            "search",
            "search",
            "-s",
            str(FIXTURE),
            "-r",
            "bm25",
            "--server",
            "docs",
            "-c",
            str(_config(tmp_path)),
        ],
    )
    assert res.exit_code == 0
    assert "docs__search" in res.output and "web__search" not in res.output


def test_cli_search_errors(tmp_path: Path) -> None:
    cfg = str(_config(tmp_path))
    missing = runner.invoke(app, ["search", "q", "-s", "nope", "-r", "bm25", "-c", cfg])
    assert missing.exit_code == ExitCode.USAGE
    too_many = runner.invoke(app, ["search", "q", "-s", str(FIXTURE), "-k", "500", "-c", cfg])
    assert too_many.exit_code != 0
