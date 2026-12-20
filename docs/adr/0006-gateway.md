# ADR 0006: Gateway tools and upstream connections

Status: accepted. Date: 2026-12-20. Implements open decisions Q8 and Q9 for M5.

## Decision
The gateway is an MCP server that lists exactly two tools, whatever the number of upstream tools.

- **`search_tools(query, k?, servers?)`** ranks the tools in the loaded snapshot with the
  configured retriever and returns, best first, each tool's qualified `name`, `server`,
  `description`, full `inputSchema` and `score` (Q8). It also returns `degraded`, `searched`
  (how many tools were ranked) and `cached`. `k` defaults to `retrieval.search.default_k` and
  may not exceed `max_k`. The server instructions tell the agent to search once per step.
- **`call_tool(name, arguments)`** checks that the tool exists and is permitted, validates the
  arguments against the tool's input schema, forwards the call to the upstream that owns it and
  returns the upstream's result unchanged.
- Retrieved tools are **not** added to `tools/list` and no `tools/list_changed` is sent (Q9).

## Errors
Every expected failure is a tool result with `isError: true` and the text
`{"error": {"code": ..., "message": ...}}`, so an agent or the evaluation can act on the code:
`invalid_argument`, `unknown_server`, `no_index`, `tool_not_found`, `tool_not_permitted`,
`invalid_arguments`, `upstream_unavailable`, `upstream_timeout`, `result_too_large`.
Invalid arguments are rejected before the upstream is contacted.

## Upstream connections
- An upstream is connected on its first call and the connection is reused.
- Each connection runs in its own task, because the SDK's transports must be opened and closed
  in the same task.
- `gateway.per_upstream_concurrency` caps concurrent calls per upstream, and
  `gateway.call_timeout_s` bounds each call.
- A failed call drops the connection and retries once on a fresh one.

## Other behaviour
- `gateway.policy` allow and deny lists (shell wildcards on qualified names) hide tools from
  search and block calls.
- Repeated searches are served from an LRU cache (`gateway.cache`).
- The harness entry point `RetrieverSelector` implements the `ToolSelector` contract with the
  same tool definitions, so the evaluation sees exactly what an agent would.

## Not built yet
Streamable HTTP transport for the gateway itself, refreshing the index when an upstream's tools
change, and the reranker.
