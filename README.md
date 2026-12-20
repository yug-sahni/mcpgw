# mcpgw: MCP Tool Retrieval Gateway

Query-aware tool retrieval for agents connected to many MCP servers. The gateway indexes tools
from upstream servers and exposes only the tools relevant to a natural-language query.

Goals: efficiency (fewer tool tokens), accuracy (relevant tools retrieved), scalability.
Task success is *measured*, not assumed.

## Decisions so far
| Area | Choice | Record |
|---|---|---|
| Embedding model | BGE-M3 | `docs/adr/0004-embedding-model.md` |
| LLMs (free only) | Gemini 3.5 Flash-Lite agent, GLM 5.3 second agent, Qwen 3.8 27B data generator | `docs/adr/0003-llm-roles.md` |
| Retrievers | random, BM25, dense, hybrid (RRF) | `docs/adr/0005-retrieval-baselines.md` |
| Gateway | Two tools: `search_tools` (full schemas, once per step) and `call_tool` | `docs/adr/0006-gateway.md` |
| Demo servers | 11 live servers: 6 reference, 5 maintained replacements | `docs/adr/0008-demo-servers.md` |
| Transports and scope | stdio and HTTP, protocol 2025-11-25; no reranker, no live refresh | `docs/adr/0009-scope-and-protocol.md` |
| Evaluation | LiveMCPBench corpus, generated queries and distractors, retrieval and end-to-end runs | `docs/adr/0007-dataset-and-evaluation.md` |
| Platforms | macOS and Linux | `docs/adr/0002-platforms.md` |

All 18 questions, with answers and owners, are in `docs/open-decisions.md`.

## Develop
Works on macOS and Linux. Install [uv](https://docs.astral.sh/uv/) first
(`curl -LsSf https://astral.sh/uv/install.sh | sh`) and [Git LFS](https://git-lfs.com) (`brew install git-lfs && git lfs install`).
```bash
uv sync
uv run pre-commit install
cp .env.example .env   # add the free-tier API keys
make check             # lint, type check and fast tests
```
See `docs/adr/` for interface decisions.

## Ingest tools (M1 + M2)
```bash
cp mcpgw.example.yaml mcpgw.yaml   # edit upstreams; secrets are named env vars, never values
uv run mcpgw ingest --label 2026-12-20
uv run mcpgw snapshot list
```
Each run stores an immutable snapshot in `data/mcpgw.sqlite` and exports canonical JSONL to
`data/snapshots/<label>.jsonl`. One failing server never blocks the others (the snapshot is marked
partial); `--strict` refuses to write unless every server succeeds, and `--servers` limits the run.

## Shared fixture
`tests/fixtures/data/sample_tools.jsonl` is a 12-tool, 4-server snapshot in contract-A format,
for building retrieval and evaluation code before real ingestion data exists. Regenerate it with
`uv run python -m tests.fixtures.sample_corpus`; a test fails if it goes stale.

## Search tools (M3 + M4)
```bash
uv run mcpgw search "show recent commits" -s tests/fixtures/data/sample_tools.jsonl -r bm25
uv sync --extra dense                      # BGE-M3 for dense and hybrid (about 2.3 GB once)
uv run mcpgw index build -s 2026-12-20     # embed a snapshot's tools and cache the vectors
uv run mcpgw search "grab this webpage" -s 2026-12-20 -r hybrid -k 8
```
`-s` takes a snapshot label or a JSONL path; `--server` limits the search to some aliases.
`uv run pytest -m slow` runs the real BGE-M3 test.

## Run the gateway (M5)
```bash
uv run mcpgw ingest --label 2026-12-20        # snapshot the upstreams in mcpgw.yaml
uv run mcpgw serve -s 2026-12-20 -r hybrid     # MCP server over stdio
```
Over HTTP instead of stdio (localhost by default; set `MCPGW_AUTH_TOKEN` to require a token):
```bash
uv run mcpgw serve -s 2026-12-20 -r hybrid --transport http --port 8765   # http://127.0.0.1:8765/mcp
```
An agent connects to `mcpgw serve` like any MCP server and sees two tools:
`search_tools` (query, optional `k` and `servers`) returns the best-matching tools with their full
input schemas, and `call_tool` (`name`, `arguments`) forwards the call to the right upstream.
Errors come back as `{"error": {"code": ..., "message": ...}}`; see `docs/adr/0006-gateway.md`.

## Experiments (M6 + M7)
```bash
scripts/run_experiments.sh    # every step in order; safe to rerun, resumes after daily limits
```
Or one step at a time:
```bash
uv run mcpgw dataset livemcpbench                                 # corpus and 90 gold queries
uv sync --extra report                                            # charts in the reports
uv run mcpgw eval retrieval --retrievers random,bm25,hybrid      # reports/retrieval.md, .csv, charts
uv run mcpgw dataset expand && uv run mcpgw dataset generate      # generator model (Groq)
uv run mcpgw eval agent --setups all-tools,gateway-hybrid --split test   # agent (Gemini)
```
Results so far are in `docs/results/`.
