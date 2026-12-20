# ADR 0008: Upstream servers for the demo

Status: accepted. Date: 2026-12-20. Resolves SRS open decision Q2.

## Decision
Eleven live servers. They are used for the demo and the end-to-end runs through
`mcpgw serve`. Retrieval at scale is measured on LiveMCPBench instead (ADR 0007).

| Alias | Server | Launch | Needs |
|---|---|---|---|
| fs | Filesystem (reference) | `npx @modelcontextprotocol/server-filesystem` | nothing |
| git | Git (reference) | `uvx mcp-server-git` | nothing |
| memory | Memory (reference) | `npx @modelcontextprotocol/server-memory` | nothing |
| time | Time (reference) | `uvx mcp-server-time` | nothing |
| thinking | Sequential Thinking (reference) | `npx @modelcontextprotocol/server-sequential-thinking` | nothing |
| fetch | Fetch (reference) | `uvx mcp-server-fetch` | nothing |
| sqlite | DBHub by Bytebase, 2.3.0 | `npx @bytebase/dbhub --dsn sqlite:///…` | a SQLite file |
| postgres | Postgres MCP Pro by Crystal DBA, 0.3.0 | `uvx postgres-mcp --access-mode=restricted` | a local PostgreSQL |
| github | GitHub's official server | `docker run ghcr.io/github/github-mcp-server` | Docker, a GitHub token |
| gitlab | `@zereight/mcp-gitlab`, 3.4.1 | `npx @zereight/mcp-gitlab` | a GitLab token |
| docker | `mcp-server-docker` by ckreiling, 0.3.0 | `uvx mcp-server-docker` | Docker |

## Reasons
- **Why the four were replaced:** the reference SQLite, PostgreSQL, GitHub and GitLab servers
  are archived, with no maintenance or security fixes. Each was replaced by a maintained server
  that was updated in December 2026.
- **GitHub:** GitHub's own server is the official successor to the archived one.
- **GitLab:** GitLab's built-in server is remote-only and must be enabled by a group owner. The
  community server runs locally over stdio with a personal token, so it suits a demo better.
- **Postgres MCP Pro:** runs in `restricted` (read-only) mode, so the demo cannot change data.
- **DBHub:** maintained and also supports PostgreSQL, so it could stand in for both databases if
  needed.
- **Versions** are pinned so the tool lists, and therefore the retrieval results, stay the same
  between runs. Only the GitHub image is unpinned, because it publishes no version tags.

## Before a demo
1. Start Docker Desktop.
2. Create `data/demo.sqlite`.
3. Run PostgreSQL locally.
4. Fill in `GITHUB_TOKEN`, `GITLAB_TOKEN` and `POSTGRES_URL` in `.env`.

The first six servers need none of this, so a minimal demo can use only those.
