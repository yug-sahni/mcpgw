# What this project adds (open decision Q14)

Decided 2026-12-20, after checking the closest related work. Every paper cited below was looked
up; where only the abstract could be read, that is said.

## The closest work, and what it already covers

| Work | What it already shows | What it leaves open for us |
|---|---|---|
| RAG-MCP (Gan and Sun, 2025, arXiv:2505.03275) | Dense retrieval in front of the LLM more than triples tool-selection accuracy and cuts prompt tokens by over half | One retriever, whole-request search, a synthetic stress test |
| ScaleMCP (2025, arXiv:2505.06416) | The agent calls an MCP retrieval tool itself; tool documents are embedded with synthetic questions | No comparison of lexical, dense and hybrid retrieval on one real MCP corpus |
| MCP-Zero (2025, arXiv:2506.01056) | The agent requests tools step by step, routing server first and then tool, over about 2,800 tools | Its own dataset; measures selection, not the trade-off with end-to-end success |
| LiveMCPBench (2025, arXiv:2508.01780) | 95 real tasks over 70 servers and 527 tools; about half of agent failures come from tool retrieval | Compares agents and models, not retrieval methods |
| MCP-Bench (ICLR 2026, arXiv:2508.20453) | 28 live servers, 250 tools, fuzzy instructions without tool names | An agent benchmark; retrieval is not varied |
| Semantic tool discovery for LLMs (2026, arXiv:2603.20313) | Dense retrieval over 121 tools on 5 servers: 97.1% hit rate at k=3, 99.6% fewer tool tokens | Small, single-tool queries, one method |
| SCOUT (PayPal, 2026, arXiv:2608.23992; abstract only) | An MCP gateway with `tool_search` and `execute_tool`, BM25 and dense hybrid with RRF, about 99% fewer tool tokens in production | Production report; the abstract gives no public benchmark, ablation or code |
| Completeness and cost of retrieval structures (2026, arXiv:2610.41905) | Six retrieval structures on ToolRet, AppWorld and MCP-Bench; complete tool sets are rare for multi-tool requests and predict success | Not MCP-gateway shaped; no tool-count or distractor sweep on one corpus |
| Plan or retrieve first? (2026, arXiv:2610.19068) | Planning before retrieval wins on multi-tool queries; retrieving first wins on single-tool ones | ToolBench APIs, not MCP servers |

**Three things this project does not claim as new:**
- An MCP gateway that exposes a search tool and a call tool (SCOUT, and commercial "tool search"
  features).
- Hybrid BM25 and dense retrieval for tools (SCOUT).
- Searching per step for multi-tool requests (MCP-Zero, the completeness study, the planning
  study).

**Description expansion** is a variant of ScaleMCP's synthetic questions and of document
expansion in information retrieval. It is the technique this project tests, not a new invention.

## Contribution
A reproducible, controlled study of query-aware tool retrieval as an MCP gateway. It changes
one factor at a time on the same real MCP tools and connects retrieval quality to both token
cost and agent outcomes. Concretely:

1. **One corpus, every factor.** On LiveMCPBench's 525 real tools and 90 human-annotated tasks,
   plus about 110 generated queries, the same harness varies:
   - the retrieval method: random, BM25, BGE-M3 dense, hybrid, and each with description
     expansion
   - how the agent searches: once per request or once per step
   - the number of tools: nested sets from 50 to 525
   - look-alike distractor tools
   - how vague the query is: the tool is named, the action is described, or only the goal is

   The related work varies one or two of these, each on its own dataset.
2. **Efficiency and success measured together.** Each setup reports the tool tokens sent,
   latency, and whether an agent still retrieves, selects and correctly calls every needed tool
   (Q5, criteria 1–3), compared with sending all tools. A smaller context is not assumed to help.
3. **Free and exactly reproducible.**
   - Corpus, embedding model, demo servers and dependencies are all pinned.
   - Every LLM response is cached with its provider, model and date.
   - Only free-tier models are used.

   Anyone can rebuild every number with one script, and a repeat run gives identical retrieval
   metrics.
4. **An open, drop-in implementation.** `mcpgw` runs with any MCP client over stdio against
   real servers. The production gateways in the related work describe their design but do not
   publish their code or benchmark.

## Results that support it so far
- **Searching per step** finds 75.5% of the needed tools on LiveMCPBench (BM25, k=8). One search
  for the whole request finds 41.8%. Per-step search still sends about 96% fewer tool tokens than
  listing all 525 tools. This agrees with MCP-Zero and the completeness study, on a different
  corpus.
- **Recall falls as tools are added:** per-step BM25 at k=5 drops from 83% at 50 tools to 68% at
  525. Random retrieval drops much faster, so the decline is not an artefact of the sampling.

Still to come: dense, hybrid, expansion and distractor results, and the end-to-end runs
(`scripts/run_experiments.sh`).

## For the report
- Say "reproducible controlled study" and "open implementation". Do not say "first MCP
  gateway" or "novel retrieval method".
- In related work, cite RAG-MCP, ScaleMCP, MCP-Zero, LiveMCPBench, MCP-Bench, the 2026 semantic
  tool discovery paper, SCOUT and the 2026 completeness study.
- Agam's list also names MCP-Atlas, MCP-ToolBench++ and ComplexMCP. These are agent benchmarks.
  Cite them as such after reading their abstracts.
