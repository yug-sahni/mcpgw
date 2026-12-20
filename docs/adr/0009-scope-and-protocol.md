# ADR 0009: Transports, protocol revision and what is out of scope

Status: accepted. Date: 2026-12-20. Completes open decision Q7 and records three scope decisions.

## Transports (Q7)
- **Upstreams:** stdio and streamable HTTP are both supported and tested. The HTTP connector is
  tested against the gateway itself.
- **The gateway** serves stdio or streamable HTTP (`mcpgw serve --transport http`):
  - It binds to 127.0.0.1 by default.
  - If `MCPGW_AUTH_TOKEN` is set, every request needs `Authorization: Bearer <token>`; a missing
    or wrong token gets 401.
  - Serving on any other address without a token is refused.
  - Over HTTP, each client session gets its own upstream connections.

## Protocol revision (Q7)
- **Pinned revision:** 2025-11-25.
- **Evidence:** every real server ingested on 2026-12-20 negotiated it. That was the six
  reference servers, DBHub (SQLite and PostgreSQL) and the GitLab server, and each snapshot
  records it.
- **SDK:** the MCP Python SDK is locked at 2.3.0 in `uv.lock`. It also accepts the newer
  2026-07-28 revision when a server offers it.
- **When to revisit:** if a server stops negotiating 2025-11-25, update the SDK and this ADR
  together.

## Out of scope
- **Cross-encoder reranker.** Dropped. Q3 settled on BGE-M3 as the only model. A reranker would
  add a second model to pin, download and justify, and the plan's time is better spent on the
  factors in the research statement. The `hybrid_rerank` option and the `reranker` config are
  removed.
- **Live refresh when an upstream's tools change.** The gateway serves a fixed snapshot. To pick
  up changed tools, run `mcpgw ingest` again and restart `mcpgw serve`. This keeps experiments
  reproducible: a run always names the snapshot it used.
- **Real tool execution in the evaluation.** The end-to-end runs simulate tool results (ADR 0007).
  The demo calls the real servers.

## Found while testing the real servers
- **First launch:** `npx` and `uvx` download each server, which can take longer than the
  30-second default. Use `timeout_s: 240` for the first ingest.
- **Environment:** servers start with a minimal environment (the MCP SDK's default), so a proxy
  or custom certificate setting must be passed with `env`. A normal Mac needs neither.
- **Server logs** are written to stderr and do not affect the protocol.
