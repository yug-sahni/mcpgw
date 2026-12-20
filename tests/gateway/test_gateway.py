import json
from pathlib import Path
from typing import Any

import pytest
from mcp import Client, types

from mcpgw.contracts.records import ToolRecord
from mcpgw.gateway import Gateway, Policy, RetrieverSelector, build_server
from mcpgw.gateway.cache import TTLCache
from mcpgw.retrieval import BM25Retriever

from .conftest import ALIASES, FakeCaller, fake_connector, make_config

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def gateway(
    tmp_path: Path,
    records: list[ToolRecord],
    fakes: dict[str, FakeCaller] | None = None,
    **overrides: Any,
) -> Gateway:
    fakes = fakes if fakes is not None else {a: FakeCaller() for a in ALIASES}
    cfg = make_config(tmp_path, **overrides)
    return Gateway(cfg, records, BM25Retriever(records), connector=fake_connector(fakes), env={})


def error_of(result: types.CallToolResult) -> dict[str, str]:
    assert result.is_error
    block = result.content[0]
    assert isinstance(block, types.TextContent)
    err: dict[str, str] = json.loads(block.text)["error"]
    return err


def payload(result: types.CallToolResult) -> dict[str, Any]:
    assert not result.is_error, result.content
    assert result.structured_content is not None
    data: dict[str, Any] = result.structured_content
    return data


async def test_lists_only_the_two_gateway_tools(tmp_path: Path, records: list[ToolRecord]) -> None:
    async with Client(build_server(gateway(tmp_path, records))) as client:
        tools = (await client.list_tools()).tools
        assert sorted(t.name for t in tools) == ["call_tool", "search_tools"]
        assert "search_tools" in (client.instructions or "")


async def test_search_returns_full_schemas(tmp_path: Path, records: list[ToolRecord]) -> None:
    async with Client(build_server(gateway(tmp_path, records))) as client:
        res = payload(await client.call_tool("search_tools", {"query": "read a file", "k": 3}))
    assert res["tools"][0]["name"] == "fs__read_file"
    first = res["tools"][0]
    assert set(first) == {"name", "server", "description", "inputSchema", "score"}
    assert first["inputSchema"]["required"] == ["path"]
    assert first["server"] == "fs"
    assert len(res["tools"]) <= 3 and res["searched"] == 12 and not res["degraded"]


async def test_search_uses_default_k_and_server_filter(
    tmp_path: Path, records: list[ToolRecord]
) -> None:
    gw = gateway(tmp_path, records, retrieval={"search": {"default_k": 2}})
    async with Client(build_server(gw)) as client:
        res = payload(await client.call_tool("search_tools", {"query": "show file changes"}))
        assert len(res["tools"]) == 2
        res = payload(
            await client.call_tool("search_tools", {"query": "search", "servers": ["web"]})
        )
        assert [t["name"] for t in res["tools"]] == ["web__search"]
        assert res["searched"] == 2


@pytest.mark.parametrize(
    ("args", "code"),
    [
        ({"query": "  "}, "invalid_argument"),
        ({"query": "file", "k": 0}, "invalid_argument"),
        ({"query": "file", "k": 51}, "invalid_argument"),
        ({"query": "file", "servers": ["nope"]}, "unknown_server"),
    ],
)
async def test_search_errors(
    tmp_path: Path, records: list[ToolRecord], args: dict[str, Any], code: str
) -> None:
    async with Client(build_server(gateway(tmp_path, records))) as client:
        assert error_of(await client.call_tool("search_tools", args))["code"] == code


async def test_repeated_search_is_cached(tmp_path: Path, records: list[ToolRecord]) -> None:
    async with Client(build_server(gateway(tmp_path, records))) as client:
        a = payload(await client.call_tool("search_tools", {"query": "read a file"}))
        b = payload(await client.call_tool("search_tools", {"query": "read a file"}))
    assert not a["cached"] and b["cached"] and a["tools"] == b["tools"]


async def test_policy_hides_and_blocks_tools(tmp_path: Path, records: list[ToolRecord]) -> None:
    gw = gateway(tmp_path, records, gateway={"policy": {"deny": ["fs__write_*"]}})
    async with Client(build_server(gw)) as client:
        res = payload(await client.call_tool("search_tools", {"query": "write a file", "k": 12}))
        assert "fs__write_file" not in [t["name"] for t in res["tools"]]
        out = await client.call_tool(
            "call_tool", {"name": "fs__write_file", "arguments": {"path": "a", "content": "b"}}
        )
        assert error_of(out)["code"] == "tool_not_permitted"


async def test_call_tool_forwards_to_the_right_upstream(
    tmp_path: Path, records: list[ToolRecord]
) -> None:
    fakes = {a: FakeCaller() for a in ALIASES}
    async with Client(build_server(gateway(tmp_path, records, fakes))) as client:
        out = await client.call_tool(
            "call_tool", {"name": "fs__read_file", "arguments": {"path": "/etc/hosts"}}
        )
        await client.call_tool("call_tool", {"name": "fs__read_file", "arguments": {"path": "b"}})
    assert not out.is_error
    block = out.content[0]
    assert isinstance(block, types.TextContent) and block.text.startswith("read_file ok")
    assert fakes["fs"].calls == [
        ("read_file", {"path": "/etc/hosts"}),
        ("read_file", {"path": "b"}),
    ]
    assert fakes["fs"].connects == 1  # the connection is reused
    assert fakes["git"].calls == []


@pytest.mark.parametrize(
    ("args", "code"),
    [
        ({"name": "fs__nope", "arguments": {}}, "tool_not_found"),
        ({"name": "fs__read_file", "arguments": {}}, "invalid_arguments"),
        ({"name": "fs__read_file", "arguments": {"path": 3}}, "invalid_arguments"),
    ],
)
async def test_call_tool_rejects_bad_calls(
    tmp_path: Path, records: list[ToolRecord], args: dict[str, Any], code: str
) -> None:
    fakes = {a: FakeCaller() for a in ALIASES}
    async with Client(build_server(gateway(tmp_path, records, fakes))) as client:
        assert error_of(await client.call_tool("call_tool", args))["code"] == code
    assert fakes["fs"].calls == []  # rejected before reaching the upstream


async def test_call_tool_reconnects_once(tmp_path: Path, records: list[ToolRecord]) -> None:
    fakes = {a: FakeCaller() for a in ALIASES}
    fakes["git"].fail_times = 1
    async with Client(build_server(gateway(tmp_path, records, fakes))) as client:
        out = await client.call_tool("call_tool", {"name": "git__log", "arguments": {}})
    assert not out.is_error
    assert fakes["git"].connects == 2


async def test_call_tool_gives_up_after_the_retry(
    tmp_path: Path, records: list[ToolRecord]
) -> None:
    fakes = {a: FakeCaller() for a in ALIASES}
    fakes["git"].fail_times = 5
    async with Client(build_server(gateway(tmp_path, records, fakes))) as client:
        out = await client.call_tool("call_tool", {"name": "git__log", "arguments": {}})
    assert error_of(out)["code"] == "upstream_unavailable"


async def test_call_tool_timeout(tmp_path: Path, records: list[ToolRecord]) -> None:
    fakes = {a: FakeCaller() for a in ALIASES}
    fakes["web"].delay_s = 5
    gw = gateway(tmp_path, records, fakes, gateway={"call_timeout_s": 0.2})
    async with Client(build_server(gw)) as client:
        out = await client.call_tool(
            "call_tool", {"name": "web__search", "arguments": {"query": "mcp"}}
        )
    assert error_of(out)["code"] == "upstream_timeout"


async def test_call_tool_result_size_limit(tmp_path: Path, records: list[ToolRecord]) -> None:
    fakes = {a: FakeCaller() for a in ALIASES}
    fakes["git"].payload_bytes = 5000
    gw = gateway(tmp_path, records, fakes, gateway={"max_result_bytes": 1000})
    async with Client(build_server(gw)) as client:
        out = await client.call_tool("call_tool", {"name": "git__log", "arguments": {}})
    assert error_of(out)["code"] == "result_too_large"


def test_selector_returns_tool_definitions(records: list[ToolRecord]) -> None:
    sel = RetrieverSelector(records, BM25Retriever(records))
    res = sel.select("show recent commits", k=2)
    assert res.tools[0].name == "git__log"
    assert len(res.tools) == len(res.scores) == 2
    assert sel.select("search", k=5, servers=["docs"]).tools[0].name == "docs__search"


def test_policy_patterns() -> None:
    p = Policy(allow=["git__*", "fs__read_*"], deny=["git__commit"])
    assert p.permits("git__log") and p.permits("fs__read_file")
    assert not p.permits("git__commit") and not p.permits("web__search")
    assert Policy().permits("anything__at_all")


def test_ttl_cache() -> None:
    now = [0.0]
    c: TTLCache[int] = TTLCache(entries=2, ttl_s=10, clock=lambda: now[0])
    c.put("a", 1)
    c.put("b", 2)
    c.put("c", 3)
    assert c.get("a") is None and c.get("c") == 3  # oldest evicted
    now[0] = 11
    assert c.get("c") is None  # expired
    TTLCache[int](entries=0, ttl_s=1).put("x", 1)
