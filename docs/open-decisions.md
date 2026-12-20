# Open decisions (SRS 2.1.6, Q1–Q17, plus Q18)

Every question from the SRS with its answer or current proposal, an owner and the build stage it
is needed before. Update the **Status** column as decisions are made, and record anything that
changes a shared contract, the config or a default in an ADR.

Owners: **D1** = yug-sahni (system development: ingestion, storage, indexing, retrieval,
gateway). **D2** = AgamGulati (research and evaluation: server selection, metadata collection,
benchmark queries, gold labels, metrics, analysis). **Both** = decided together.

## Research statement
A reproducible comparison of lexical, dense and hybrid retrieval methods over a curated corpus of
real MCP tools. It evaluates how query vagueness, near-duplicate tools, multi-tool requests and
tool-description expansion affect retrieval accuracy, token efficiency and latency.

| ID | Decision | Answer | Owner | Needed before | Status |
|---|---|---|---|---|---|
| Q1 | Team size and schedule | 2 developers, 8-week plan. Out of scope: 5,000-tool scale, fine-tuned retriever, poisoned-description detection | Both | Planning | **Decided** |
| Q2 | Upstream servers | Filesystem, Git, Memory, Time, Sequential Thinking and Fetch (reference); DBHub for SQLite and PostgreSQL; GitHub's official server; `@zereight/mcp-gitlab`; `mcp-server-docker`. For the demo and end-to-end runs; retrieval at scale uses LiveMCPBench. See [ADR 0008](adr/0008-demo-servers.md) | D2 | Ingestion | **Decided** |
| Q3 | Embedding model | BGE-M3 (`BAAI/bge-m3`). See [ADR 0004](adr/0004-embedding-model.md) | D1 | Dense index | **Decided** |
| Q4 | LLM provider, models and spend cap | Free models only: Gemini 3.5 Flash-Lite (agent), GLM 5.3 on OpenRouter (second agent), Qwen 3.8 27B on Groq (generator); `budget_usd: 0`. See [ADR 0003](adr/0003-llm-roles.md) | D2 | Dataset | **Decided** |
| Q5 | End-to-end task success | Success only if all hold: (1) every required tool is retrieved; (2) the agent selects the correct tools; (3) generated arguments pass schema validation; (4) simulated execution returns the expected results; (5) the final answer meets the task's predefined criteria | D2 | End-to-end evaluation | **Decided** |
| Q6 | Distractor tools | Plausible-looking synthetic tools, flagged as synthetic, written by the generator model; check the system can tell them apart. Built: one look-alike for each of 100 sampled tools on `synth-*` servers ([ADR 0007](adr/0007-dataset-and-evaluation.md)) | D2 | Evaluation harness | **Decided** |
| Q7 | Transports and MCP spec revision | stdio and streamable HTTP, for upstreams and for the gateway (HTTP with an optional bearer token, refused off localhost without one). Pinned revision 2025-11-25, negotiated by every real server tested; SDK 2.3.0 locked. See [ADR 0009](adr/0009-scope-and-protocol.md) | D1 | Gateway | **Decided** |
| Q8 | `search_tools` result format | Full schemas: name, description and complete input schema. The agent calls `search_tools` once per step. Built: [ADR 0006](adr/0006-gateway.md) | D1 | Gateway | **Decided** |
| Q9 | Expose tools through `tools/list_changed` | No: unnecessary and complicated. Built that way: [ADR 0006](adr/0006-gateway.md) | D1 | Gateway | **Decided** |
| Q10 | Dataset size and split | About 200 queries: about 120 development, about 80 test. Built: 90 LiveMCPBench queries (54 dev / 36 test) plus about 110 generated, split 60/40 ([ADR 0007](adr/0007-dataset-and-evaluation.md)) | D2 | Dataset | **Decided** |
| Q11 | Redistributing tool descriptions | Record every server's license; publish descriptions only where permitted | D2 | Release | **Decided** |
| Q12 | Method tested | Description expansion, developed alongside a baseline, then evolved. A variant of ScaleMCP's synthetic questions and of document expansion, tested here rather than claimed as new. Built: `+exp` retrievers ([ADR 0007](adr/0007-dataset-and-evaluation.md)) | Both | After baselines | **Decided** |
| Q13 | Platform support | macOS and Linux; no Windows. See [ADR 0002](adr/0002-platforms.md) | Both | CI setup | **Decided** |
| Q14 | Existing work and our contribution | The closest work (RAG-MCP, ScaleMCP, MCP-Zero, LiveMCPBench, MCP-Bench, semantic tool discovery 2026, SCOUT, the 2026 completeness and planning studies) is compared in [docs/contribution.md](contribution.md). Contribution: a reproducible, controlled study on one real MCP corpus, with efficiency and agent success measured together, free to rerun, with an open implementation. Not claimed: the gateway design, hybrid retrieval or per-step search as new | D2 | Report | **Decided** |
| Q15 | Storage of data and results | Git LFS (`.gitattributes`) | Both | Before large files land | **Decided** |
| Q16 | Leakage threshold | Query-to-tool lexical coverage; pilot on 30 queries, then fix the threshold before generating at scale. Pilot: median 0.25, p90 0.39, so threshold 0.40 (provisional) | D2 | Dataset | **Decided** |
| Q17 | Token counting | Token usage reported by the provider at runtime | D2 | End-to-end evaluation | **Decided** |
| Q18 | Vector store | Provisional: in-memory matrix with vectors cached on disk. See [ADR 0005](adr/0005-retrieval-baselines.md) | D1 | Dense index | **Provisional** |

## Next to decide
1. **Q18:** confirm the in-memory index once the full experiments have run.
