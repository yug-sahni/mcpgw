from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import types

from mcpgw.config import Config, UpstreamConfig, parse_config
from mcpgw.contracts.records import ToolRecord, read_snapshot
from mcpgw.ingestion.session import Connector

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "data" / "sample_tools.jsonl"
ALIASES = ("docs", "fs", "git", "web")


@dataclass
class FakeCaller:
    """Stands in for an upstream session that can run tools."""

    fail_times: int = 0
    delay_s: float = 0.0
    payload_bytes: int = 0
    connects: int = 0
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    async def call_tool(
        self, name: str, arguments: dict[str, Any], timeout_s: float | None = None
    ) -> types.CallToolResult:
        self.calls.append((name, arguments))
        if self.fail_times:
            self.fail_times -= 1
            raise ConnectionResetError("upstream went away")
        if self.delay_s:
            await anyio.sleep(self.delay_s)
        text = "x" * self.payload_bytes if self.payload_bytes else f"{name} ok {arguments}"
        return types.CallToolResult(content=[types.TextContent(type="text", text=text)])


def fake_connector(fakes: Mapping[str, FakeCaller]) -> Connector:
    @asynccontextmanager
    async def connect(
        upstream: UpstreamConfig, secrets: Mapping[str, str], timeout_s: float
    ) -> AsyncIterator[Any]:
        fake = fakes[upstream.alias]
        fake.connects += 1
        yield fake

    return connect


def make_config(tmp_path: Path, **overrides: Any) -> Config:
    data: dict[str, Any] = {
        "config_version": 1,
        "upstreams": [{"alias": a, "transport": "stdio", "command": "unused"} for a in ALIASES],
        **overrides,
    }
    return parse_config(data, base_dir=tmp_path, env={})


@pytest.fixture(scope="session")
def records() -> list[ToolRecord]:
    return read_snapshot(FIXTURE)
