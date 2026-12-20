"""The gateway's MCP server: two tools instead of every upstream tool.

``search_tools`` returns the most relevant tools with their full schemas (open decision Q8), and
``call_tool`` forwards a call to the upstream that owns the tool. The agent searches once per
step. Retrieved tools are not added to ``tools/list`` (open decision Q9).
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Any

import anyio
from jsonschema import exceptions as js_exceptions
from jsonschema import validators
from mcp import types
from mcp.server.mcpserver import MCPServer

from mcpgw import __version__
from mcpgw.config import Config
from mcpgw.contracts.errors import GatewayError, ToolErrorCode
from mcpgw.contracts.records import ToolRecord
from mcpgw.contracts.retrieval import RetrievalFilter, Retriever
from mcpgw.gateway.cache import TTLCache
from mcpgw.gateway.policy import Policy
from mcpgw.gateway.upstreams import UpstreamPool
from mcpgw.ingestion.session import Connector, connect_mcp

INSTRUCTIONS = """\
This gateway gives access to many tools without listing them all.
1. Before each step of a task, call search_tools with a short description of that step.
   It returns the most relevant tools with their full input schemas.
2. Call one of them with call_tool, passing its exact name and arguments that match its schema.
3. For the next step, search again. Do not reuse an old search for a different step."""


class ToolFailure(Exception):
    """An expected failure, returned to the agent as an error result with a code."""

    def __init__(self, code: ToolErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def result(self) -> types.CallToolResult:
        body = json.dumps({"error": {"code": str(self.code), "message": self.message}})
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=body)], is_error=True
        )


def tool_error(code: ToolErrorCode, message: str) -> ToolFailure:
    return ToolFailure(code, message)


def json_result(data: dict[str, Any]) -> types.CallToolResult:
    """Structured content plus the same JSON as text, for clients that read only text."""
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(data))],
        structured_content=data,
    )


class Gateway:
    """Holds everything the two tools need. ``pool`` is set while the server is running."""

    def __init__(
        self,
        config: Config,
        records: Sequence[ToolRecord],
        retriever: Retriever,
        *,
        connector: Connector = connect_mcp,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self.config = config
        self.records = {r.qualified_name: r for r in records}
        self.aliases = frozenset(r.alias for r in records)
        self.retriever = retriever
        self.policy = Policy(config.gateway.policy.allow, config.gateway.policy.deny)
        self.permitted = frozenset(q for q in self.records if self.policy.permits(q))
        self.cache: TTLCache[dict[str, Any]] = TTLCache(
            config.gateway.cache.entries, config.gateway.cache.ttl_s
        )
        self.connector = connector
        self.env = env
        self.pool: UpstreamPool | None = None

    # search_tools -------------------------------------------------------------------------

    async def search(
        self, query: str, k: int | None = None, servers: list[str] | None = None
    ) -> dict[str, Any]:
        search_cfg = self.config.retrieval.search
        query = query.strip()
        if not query:
            raise tool_error(ToolErrorCode.INVALID_ARGUMENT, "query must not be empty")
        k = search_cfg.default_k if k is None else k
        if not 1 <= k <= search_cfg.max_k:
            raise tool_error(
                ToolErrorCode.INVALID_ARGUMENT, f"k must be between 1 and {search_cfg.max_k}"
            )
        wanted = frozenset(servers) if servers else None
        if wanted is not None and (unknown := sorted(wanted - self.aliases)):
            raise tool_error(
                ToolErrorCode.UNKNOWN_SERVER,
                f"unknown server(s): {', '.join(unknown)}; "
                f"known: {', '.join(sorted(self.aliases))}",
            )
        key = (query, k, wanted)
        if (hit := self.cache.get(key)) is not None:
            return {**hit, "cached": True}

        restricted = self.permitted != frozenset(self.records)
        flt = (
            RetrievalFilter(aliases=wanted, tool_ids=self.permitted if restricted else None)
            if wanted is not None or restricted
            else None
        )
        try:
            result = await anyio.to_thread.run_sync(self.retriever.retrieve, query, k, flt)
        except Exception as e:
            raise tool_error(ToolErrorCode.NO_INDEX, f"search failed: {e}") from e
        tools = []
        for item in result.items:
            rec = self.records[item.qualified_name]
            tools.append(
                {
                    "name": rec.qualified_name,
                    "server": rec.alias,
                    "description": rec.description or rec.title or "",
                    "inputSchema": rec.input_schema,
                    "score": round(item.score, 6),
                }
            )
        searched = sum(
            1 for q in self.permitted if wanted is None or self.records[q].alias in wanted
        )
        response: dict[str, Any] = {
            "tools": tools,
            "degraded": result.degraded,
            "searched": searched,  # how many tools the search ranked
            "cached": False,
        }
        self.cache.put(key, response)
        return response

    # call_tool ----------------------------------------------------------------------------

    def _validate(self, record: ToolRecord, arguments: dict[str, Any]) -> None:
        schema = record.input_schema or {"type": "object"}
        try:
            cls = validators.validator_for(schema)
            cls.check_schema(schema)
        except js_exceptions.SchemaError:
            return  # the upstream's schema is broken; let the upstream judge the arguments
        errors = sorted(cls(schema).iter_errors(arguments), key=lambda e: list(e.path))
        if errors:
            parts = []
            for e in errors[:5]:
                where = "/".join(str(p) for p in e.path) or "(root)"
                parts.append(f"{where}: {e.message}")
            raise tool_error(ToolErrorCode.INVALID_ARGUMENTS, "; ".join(parts))

    async def call(self, name: str, arguments: dict[str, Any] | None) -> types.CallToolResult:
        record = self.records.get(name)
        if record is None:
            raise tool_error(
                ToolErrorCode.TOOL_NOT_FOUND,
                f"no tool named {name!r}; use search_tools to find the exact name",
            )
        if name not in self.permitted:
            raise tool_error(ToolErrorCode.TOOL_NOT_PERMITTED, f"tool {name!r} is not permitted")
        args = arguments or {}
        self._validate(record, args)
        if self.pool is None:
            raise tool_error(ToolErrorCode.INTERNAL_ERROR, "gateway is not running")
        try:
            result = await self.pool.call(record.alias, record.name, args)
        except GatewayError as e:
            raise tool_error(e.code, e.message) from e
        size = len(result.model_dump_json(by_alias=True).encode("utf-8"))
        limit = self.config.gateway.max_result_bytes
        if size > limit:
            raise tool_error(
                ToolErrorCode.RESULT_TOO_LARGE, f"result is {size} bytes; the limit is {limit}"
            )
        out: types.CallToolResult = result
        return out


def build_server(gateway: Gateway) -> MCPServer[Any]:
    @asynccontextmanager
    async def lifespan(_: MCPServer[Any]) -> AsyncIterator[None]:
        async with anyio.create_task_group() as tg:
            gateway.pool = UpstreamPool(
                gateway.config, tg, connector=gateway.connector, env=gateway.env
            )
            try:
                yield
            finally:
                await gateway.pool.aclose()
                gateway.pool = None
                tg.cancel_scope.cancel()

    server: MCPServer[Any] = MCPServer(
        name="mcpgw",
        version=__version__,
        instructions=INSTRUCTIONS,
        lifespan=lifespan,
    )

    @server.tool(
        description=(
            "Find the tools relevant to one step of the task. Returns each tool's name, server, "
            "description and full input schema, best match first. Search again for each step."
        ),
        annotations=types.ToolAnnotations(read_only_hint=True, open_world_hint=False),
    )
    async def search_tools(
        query: str, k: int | None = None, servers: list[str] | None = None
    ) -> types.CallToolResult:
        """``query``: what the next step needs to do. ``k``: how many tools (default from
        config). ``servers``: only search these server aliases."""
        try:
            return json_result(await gateway.search(query, k, servers))
        except ToolFailure as f:
            return f.result()

    @server.tool(
        description=(
            "Call a tool returned by search_tools. 'name' is its exact name and 'arguments' must "
            "match its input schema."
        ),
        annotations=types.ToolAnnotations(open_world_hint=True),
    )
    async def call_tool(name: str, arguments: dict[str, Any] | None = None) -> types.CallToolResult:
        try:
            return await gateway.call(name, arguments)
        except ToolFailure as f:
            return f.result()

    return server
