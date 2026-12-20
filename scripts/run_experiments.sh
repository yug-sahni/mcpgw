#!/usr/bin/env bash
# Every experiment, in order. Each step can be rerun: cached LLM answers and finished tasks are
# reused, and a step that hits a free-tier daily limit stops cleanly and continues next time.
# Needs .env with GEMINI_API_KEY, OPENROUTER_API_KEY and GROQ_API_KEY for steps 4-6.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; [ -f .env ] && . ./.env; set +a
run() { echo; echo "==> $*"; "$@"; }

# 0. Dependencies: BGE-M3 (dense) and matplotlib (charts).
run uv sync --extra dense --extra report

# 1. Corpus and gold queries from LiveMCPBench (pinned commit). Seconds.
run uv run mcpgw dataset livemcpbench

# 2. Lexical baselines. No keys, about 10 seconds.
run uv run mcpgw eval retrieval --retrievers random,bm25 --name lexical

# 3. Dense and hybrid with BGE-M3. First run embeds 525 tools (a few minutes), then cached.
run uv run mcpgw eval retrieval --retrievers dense,hybrid --name dense-hybrid

# 4. Generator (Groq): description expansions, extra queries and distractors. About 85 requests;
#    Groq allows 100 a day, so this may finish tomorrow.
run uv run mcpgw dataset expand
run uv run mcpgw dataset generate
run uv run mcpgw dataset expand --tools data/corpora/distractor-tools.jsonl

# 5. Expansion and distractors.
run uv run mcpgw eval retrieval --retrievers bm25,bm25+exp,hybrid,hybrid+exp --name expansion
run uv run mcpgw eval retrieval \
  --tools data/corpora/livemcpbench-tools.jsonl --tools data/corpora/distractor-tools.jsonl \
  --queries data/corpora/livemcpbench-queries.jsonl --queries data/corpora/generated-queries.jsonl \
  --retrievers bm25,hybrid,hybrid+exp --sizes 100,200,400,all --name with-distractors

# 6. End to end on the test split. Main agent: Gemini 3.5 Flash-Lite (500 requests/day, so this
#    takes about two days). Second agent: GLM 5.3 on 20 tasks, two setups (50 requests/day).
run uv run mcpgw eval agent --split test \
  --setups all-tools,gateway-bm25,gateway-hybrid,gateway-hybrid+exp --name e2e-main
run uv run mcpgw eval agent --role agent_check --split test --limit 20 \
  --setups all-tools,gateway-hybrid+exp --name e2e-check

echo; echo "Reports are in reports/."
