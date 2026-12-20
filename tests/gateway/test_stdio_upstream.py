"""End to end over real stdio: agent -> gateway -> upstream subprocess.

The upstream is tests/fixtures/stdio_server.py.
"""

import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import Client, types

from mcpgw.config import parse_config
from mcpgw.contracts.records import ToolRecord
from mcpgw.gateway import Gateway, build_server
from mcpgw.retrieval import BM25Retriever

pytestmark = [pytest.mark.anyio, pytest.mark.integration]
SERVER = Path(__file__).resolve().parents[1] / "fixtures" / "stdio_server.py"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_search_then_call_a_real_upstream(tmp_path: Path) -> None:
    cfg = parse_config(
        {
            "config_version": 1,
            "upstreams": [
                {
                    "alias": "fixture",
                    "transport": "stdio",
                    "command": sys.executable,
                    "args": [str(SERVER)],
                    "timeout_s": 20,
                }
            ],
        },
        base_dir=tmp_path,
        env={},
    )

    def record(name: str, description: str, props: dict[str, Any]) -> ToolRecord:
        schema = {"type": "object", "properties": props, "required": sorted(props)}
        return ToolRecord.model_validate(
            {"alias": "fixture", "name": name, "description": description, "inputSchema": schema}
        )

    records = [
        record("echo", "Echo the given text back.", {"text": {"type": "string"}}),
        record("add", "Add two integers.", {"a": {"type": "integer"}, "b": {"type": "integer"}}),
    ]
    gw = Gateway(cfg, records, BM25Retriever(records), env={})
    async with Client(build_server(gw)) as client:
        found = await client.call_tool("search_tools", {"query": "add two numbers", "k": 1})
        assert found.structured_content is not None
        assert "fixture__add" in str(found.structured_content)
        out = await client.call_tool(
            "call_tool", {"name": "fixture__add", "arguments": {"a": 2, "b": 40}}
        )
    assert not out.is_error
    block = out.content[0]
    assert isinstance(block, types.TextContent) and block.text == "42"
