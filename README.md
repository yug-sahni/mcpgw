# mcpgw: MCP Tool Retrieval Gateway

Query-aware tool retrieval for agents connected to many MCP servers. The gateway indexes tools
from upstream servers and exposes only the tools relevant to a natural-language query.

Goals: efficiency (fewer tool tokens), accuracy (relevant tools retrieved), scalability.
Task success is *measured*, not assumed.

## Decisions so far
| Area | Choice | Record |
|---|---|---|
| Team and schedule | 2 developers, 8 weeks | `docs/open-decisions.md` (Q1) |
| Embedding model | BGE-M3 | `docs/adr/0004-embedding-model.md` |
| LLMs (free only) | Gemini 3.5 Flash-Lite agent, GLM 5.3 second agent, Qwen 3.8 27B data generator | `docs/adr/0003-llm-roles.md` |
| Retrieval use | Agent calls `search_tools` once per step | `docs/experiments/2026-12-20-retrieval-pilot.md` |
| Platforms | macOS, Linux, Windows | `docs/adr/0002-platforms.md` |

Every open question is tracked in `docs/open-decisions.md`.

## Develop
Works on macOS, Linux and Windows. Install [uv](https://docs.astral.sh/uv/) first
(`curl -LsSf https://astral.sh/uv/install.sh | sh` on macOS and Linux).
```bash
uv sync
uv run pre-commit install
cp .env.example .env   # add the free-tier API keys
make check             # macOS/Linux shortcut for the four commands below
```
Without `make` (for example on Windows):
```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest -m "not slow"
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
