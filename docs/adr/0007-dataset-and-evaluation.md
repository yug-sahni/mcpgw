# ADR 0007: Dataset, evaluation and LLM runs

Status: accepted. Date: 2026-12-20. Covers M6 and M7 and records how Q5, Q6, Q10, Q11, Q12,
Q16 and Q17 are implemented.

## Corpus (Q2, Q11)
- **Offline corpus for retrieval at scale:** LiveMCPBench at commit `36a51a1` (Apache-2.0):
  525 tools on 69 real MCP servers and 95 annotated tasks. `mcpgw dataset livemcpbench` clones
  it and writes the snapshot, the queries and a manifest (source, commit, license, server
  aliases, dropped tasks).
- **Not committed.** Q11 says publish only where permitted. LiveMCPBench permits it, but
  rebuilding from the pinned commit keeps the repo small and every copy identical.
- **The live servers in Q2** are for the demo and end-to-end runs with `mcpgw serve`, not for
  measuring retrieval at scale.

## Queries (Q10, Q16)
- **LiveMCPBench gold queries:** each task becomes a `goal` query. Each annotated tool becomes
  a gold group holding every tool with that name, since same-named tools are interchangeable.
  Five tasks name a tool that is not in the tool list and are dropped, which leaves 90. The
  annotators' steps are kept in the new `steps` field, which enables per-step search.
- **Generated queries:** about 110 more, written by the generator model (ADR 0003). That is
  three per tool for 30 tools (`named`, `action`, `goal`), plus 20 multi-tool requests with
  steps. Together with the 90 this gives about 200 queries.
- **Leakage (Q16):** an `action` or `goal` query is rejected when more than
  `dataset.leakage_threshold` of its content words appear in its gold tools' text. The pilot on
  30 human-written LiveMCPBench queries gave a median coverage of 0.25, a 75th percentile of 0.29
  and a 90th percentile of 0.39, so the threshold is set to 0.40 provisionally.
- **Split (Q10):** 60/40 dev/test, stratified by vagueness and the number of gold groups, using
  a seeded hash, so the same input always gives the same split.

## Distractors (Q6)
- For 100 sampled real tools, the generator writes a look-alike with a different job. Each is
  flagged `synthetic`, lives on a `synth-<server>` alias and is never used as gold.

## Retrieval evaluation (M7)
- **Metrics:** recall (the share of gold groups found), all found, any found, MRR, estimated
  tokens of the returned definitions, the token saving against sending every candidate tool,
  and latency (mean and 95th percentile).
- **Query modes:** `whole` searches once with the request. `step` searches once per step and
  takes the union of the results.
- **Scale:** nested candidate sets of 50, 100, 200, 400 and all tools per query and seed. Each
  set holds the query's gold tools plus a seeded sample of the rest.
- **Intervals:** 95% bootstrap intervals over queries.
- **Estimated tokens:** about 4 characters per token, used only to compare setups (Q17).

## Description expansion (Q12)
- `mcpgw dataset expand` asks the generator for four short user-style requests per tool.
- Retrievers with a `+exp` suffix index the tool text plus these requests.
- Expansions are keyed by the tool's content hash, so a changed tool is expanded again.

## End-to-end runs (Q5, Q17)
- **Setups:** `all-tools` (every candidate definition sent, capped at 800 by ADR 0003 rule 5)
  and `gateway-<retriever>` (only `search_tools` and `call_tool`).
- **Tool results are simulated:** schema-valid arguments get a success result.
- **Scoring:** Q5 criteria 1–3 (all needed tools retrieved, selected, and called with valid
  arguments) are checked in code. Criteria 4–5 need expected outputs per task, which this corpus
  does not provide, so they are not scored, and `success` means criteria 1–3.
- **Tokens:** as reported by the provider (Q17).
- **Resuming:** runs append to a JSONL file and skip finished tasks. Every LLM response is
  cached with its provider, model and date, so a run that stops at a daily limit resumes the
  next day.

## Contract changes
- `QueryRecord.steps` (optional, default empty).
- `Message.tool_calls` (optional), so an assistant turn's calls can be sent back to the model.
- Both are backwards compatible.
