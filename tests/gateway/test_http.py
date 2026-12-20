"""The gateway over streamable HTTP, reached through mcpgw's own HTTP upstream connector, so
both HTTP paths (serving and ingesting) are tested together."""

import json
import socket
from pathlib import Path

import anyio
import httpx2
import pytest
import uvicorn

from mcpgw.config import UpstreamConfig
from mcpgw.contracts.errors import ConfigError
from mcpgw.contracts.records import ToolRecord
from mcpgw.gateway import Gateway, build_server
from mcpgw.gateway.http import build_http_app, is_loopback
from mcpgw.ingestion.session import connect_mcp
from mcpgw.retrieval import BM25Retriever

from .conftest import ALIASES, FakeCaller, fake_connector, make_config

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


async def test_gateway_over_http_with_token(tmp_path: Path, records: list[ToolRecord]) -> None:
    fakes = {a: FakeCaller() for a in ALIASES}
    gw = Gateway(
        make_config(tmp_path),
        records,
        BM25Retriever(records),
        connector=fake_connector(fakes),
        env={},
    )
    app = build_http_app(build_server(gw), host="127.0.0.1", path="/mcp", token="s3cret")
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    url = f"http://127.0.0.1:{port}/mcp"
    async with anyio.create_task_group() as tg:
        tg.start_soon(server.serve)
        while not server.started:
            await anyio.sleep(0.05)
        try:
            async with httpx2.AsyncClient() as http:
                denied = await http.post(url, json={})
            assert denied.status_code == 401

            upstream = UpstreamConfig(alias="gw", transport="streamable_http", url=url)
            secrets = {"Authorization": "Bearer s3cret"}
            async with connect_mcp(upstream, secrets, 20) as session:
                page = await session.list_tools_page(None)
                assert sorted(t.name for t in page.tools) == ["call_tool", "search_tools"]
                found = await session.call_tool(  # type: ignore[attr-defined]
                    "search_tools", {"query": "show recent commits", "k": 2}
                )
                body = json.loads(found.content[0].text)
                assert body["tools"][0]["name"] == "git__log"
                out = await session.call_tool(  # type: ignore[attr-defined]
                    "call_tool", {"name": "git__log", "arguments": {}}
                )
                assert not out.is_error
        finally:
            server.should_exit = True
    assert fakes["git"].calls == [("log", {})]


def test_refuses_open_network_without_token(records: list[ToolRecord], tmp_path: Path) -> None:
    gw = Gateway(make_config(tmp_path), records, BM25Retriever(records), env={})
    with pytest.raises(ConfigError, match="MCPGW_AUTH_TOKEN"):
        build_http_app(build_server(gw), host="0.0.0.0", path="/mcp", token=None)
    assert build_http_app(build_server(gw), host="0.0.0.0", path="/mcp", token="t") is not None


def test_is_loopback() -> None:
    assert is_loopback("127.0.0.1") and is_loopback("localhost") and is_loopback("::1")
    assert not is_loopback("0.0.0.0") and not is_loopback("example.com")
