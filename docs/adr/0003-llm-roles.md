# ADR 0003: LLM roles and models

Status: accepted. Date: 2026-12-20. Resolves SRS open decision Q4.

## Context
The project uses free models only, with no purchases of any kind, including one-time API credits.
The development machine is a MacBook with 16 GB RAM, which rules out running a strong model
locally. Request volume is low.

## Decision

| Role (`llm.<role>`) | Model | Provider | Free limit |
|---|---|---|---|
| `agent`: main agent | Gemini 3.5 Flash-Lite (`gemini-3.5-flash-lite`) | Google AI Studio | 10 requests/min, 250K input tokens/min, 500 requests/day |
| `agent_check`: second agent | GLM 5.3 (`z-ai/glm-5.3:free`) | OpenRouter | 20 requests/min, 50 requests/day |
| `generator`: data generator | Qwen 3.8 27B (`qwen/qwen3.8-27b`) | Groq | 10 requests/min, 100 requests/day, 8K tokens/min, 200K tokens/day |

Limits were checked on 2026-12-20. Sources differ on the Gemini and Groq limits, so confirm each one
in your own account and update `mcpgw.example.yaml` if they differ.

The config loader replaces the SRS's single `llm.provider` with these three roles. The loader
rejects a generator that uses the same model as either agent.

## Reasons
- **Gemini 3.5 Flash-Lite:** the only free quota found that fits the full evaluation.
- **GLM 5.3:** the stronger model (84.2% on MCP-Atlas, open weights, 1M context), but 50
  requests/day is too few for every run. It checks that the results hold on a second model.
- **Qwen 3.8 27B:** enough quota to write queries and distractors. A model different from the
  agents avoids testing an agent on its own writing.

## Rejected
- **Paid API models:** ruled out by the no-purchase constraint.
- **Gemini 4 Hydrogen and Gemini 3.8 Flash:** about 20 free requests/day each.
- **Cerebras:** a $5 trial that expires after 30 days and needs a payment method.
- **Local Qwen4-35B-A3B:** 16 GB only just fits a 2-bit build with about 8K context.
- **Groq as the agent:** 8K tokens/min cannot hold an all-tools prompt.

## Estimated usage
About 3 LLM calls per query.

| Work | Role | Calls | Time |
|---|---|---|---|
| Write 200 queries, 5 per call | `generator` | 40 | 1 day |
| Main evaluation, 80 queries × 5 setups | `agent` | 1,200 | ~3 days |
| Second check, 40 queries × 2 setups (all tools, best gateway setup) | `agent_check` | 240 | ~5 days |
| Final demo | `agent_check`, `agent` as backup | under 50 | same day |

Recall@k and the other retrieval metrics need no LLM calls.

## Rules for the experiments
1. Cache every response to disk, and log the model ID, provider and date. Free models can be
   withdrawn.
2. Stop at the daily limit and resume from the cache. Failed OpenRouter requests also count
   towards the limit.
3. Report tokens as the main metric, then calculate cost from list prices, with and without prompt
   caching.
4. Keep secrets out of prompts. Google may use free-tier prompts to improve its products.
5. Cap the all-tools setup at about 800 tools on Gemini, because of the 250K tokens/min limit.
6. Keep reasoning settings the same across all setups.

## Next check
Run a 20-query pilot on Gemini 3.5 Flash-Lite with all tools exposed. No MCP-Atlas score was found
for it, so revisit this decision if its tool calling is too weak.
