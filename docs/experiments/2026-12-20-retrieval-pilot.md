# Retrieval pilot, 2026-12-20

**Scope:** retrieval only. No LLM was called, so this says nothing about the agent's tool calling.
BGE-M3 was not part of this run.

## Setup
- Data: LiveMCPBench (Apache-2.0, commit 36a51a1). 525 tools from 69 real MCP servers, 95 tasks
  with human-annotated tools.
- 90 tasks used. Five were dropped because an annotated tool name had no match in the tool list.
- Retrievers: BM25, character n-gram TF-IDF, and a hybrid of both with reciprocal rank fusion.
  Text indexed: server name, tool name, description.
- Tokens counted with the o200k tokenizer. Gemini's counts will differ.

## Results, 525 tools
All tool definitions together: 85,370 tokens (mean 163 per tool, median 100).

| Query used | Retriever | k | Recall | All needed tools found | At least one found | Tokens |
|---|---|---|---|---|---|---|
| Whole request | BM25 | 8 | 36.4% | 18.9% | 61.1% | 1,955 |
| Whole request | Hybrid | 8 | 36.9% | 18.9% | 60.0% | 2,035 |
| Whole request | Hybrid | 20 | 52.0% | 28.9% | 76.7% | 5,038 |
| Whole request | Hybrid | 50 | 64.1% | 41.1% | 82.2% | 12,833 |
| One search per step | BM25 | 5 per step | 71.8% | 56.7% | 86.7% | 2,215 |
| One search per step | BM25 | 8 per step | 76.5% | 63.3% | 90.0% | 3,626 |

## Recall as tools increase (hybrid)

| Tools | Whole request, k=8 | Per step, k=5 |
|---|---|---|
| 50 | 66.1% | 83.8% |
| 100 | 56.9% | 80.5% |
| 200 | 49.8% | 76.8% |
| 400 | 42.0% | 70.9% |
| 525 | 36.9% | 69.1% |

## What it changes
1. Token savings are easy (about 94 to 98%). Recall is the hard part.
2. One search on the whole request is weak for multi-tool tasks, so the agent calls
   `search_tools` once per step. `retrieval.search.default_k` is per call.
3. k=8 is too low for a single whole-request search.
4. Keyword search misses paraphrases. This is the gap BGE-M3 must close (ADR 0004).
5. Measured mean is 163 tokens per tool, lower than the 250 assumed in planning.

## Limits
- The steps were written by annotators who knew the solution, so per-step results are optimistic.
- Other tools could also solve some tasks, so recall against one annotated set is strict.
- 90 tasks gives roughly ±8 points on recall.
