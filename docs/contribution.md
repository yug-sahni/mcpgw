# What this project adds (open decision Q14)

Draft, 2026-12-20. Check each claim about related work against the paper before it goes into
the report.

## Related work in one line each
- **LiveMCPBench, MCP-Bench, MCP-Atlas, ComplexMCP and MCP-ToolBench++:** benchmarks that
  measure how well agents complete tasks with MCP tools. They mainly ask which agent or model
  succeeds.
- **Semantic tool discovery for LLMs (2026):** dense retrieval of tools, on a smaller set
  (about 121 tools, 140 queries).

## Our contribution
1. **A gateway, not only a benchmark.** `mcpgw` is a working MCP server that sits between any
   MCP client and many MCP servers, and exposes two tools (`search_tools` and `call_tool`)
   instead of every tool definition. It runs unchanged with real servers.
2. **A controlled comparison of retrieval methods.** Random, lexical (BM25), dense (BGE-M3) and
   hybrid retrieval run on the same 525 real tools, with the same queries and metrics, and with
   confidence intervals.
3. **The factors studied one at a time:**
   - Query vagueness: named, action or goal.
   - Near-duplicate distractor tools.
   - Multi-tool requests: searching once per request or once per step.
   - Tool-description expansion.
   - The number of available tools: 50 to 525, with nested candidate sets.
4. **The efficiency against success trade-off.** Tokens and latency saved, measured together
   with whether the agent still selects and calls the right tools. A smaller context is not
   assumed to be better.
5. **Reproducible and free to run.** Pinned corpus, model and server versions, cached LLM calls
   and free-tier models only, so anyone can rerun every number.

## The finding so far
Searching once per step instead of once per request nearly doubles the share of needed tools
found: with BM25 at k=8, 75.5% against 41.8%. It still sends about 96% fewer tool tokens than
listing all 525 tools. Dense, hybrid and expansion results will show how much of the remaining
gap better retrieval can close.
