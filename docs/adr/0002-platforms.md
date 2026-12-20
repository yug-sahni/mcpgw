# ADR 0002: Supported platforms

Status: accepted. Date: 2026-12-20. Resolves SRS open decision Q13.

## Context
Development happens on macOS (Apple silicon, 16 GB RAM). The SRS assumes Linux or macOS. Windows
is kept working so that either developer can use it, and because Windows-only failures are cheap to
catch in CI and expensive to debug later (for example `os.fsync` on a read-only handle, or spawning
a stdio upstream while `sys.stderr` has no file descriptor).

## Decision
- macOS, Linux and Windows are supported for development and for running the gateway.
- CI runs the full check on `ubuntu-latest` (Python 3.11 and 3.12), `macos-latest` and
  `windows-latest` (Python 3.12). A change is not mergeable unless every job passes.
- CI calls `uv` directly instead of `make`, because `make` is not standard on Windows. The
  `Makefile` stays as a shortcut on macOS and Linux.

## Rules for code
- Use `pathlib`; never build paths with `/` or `\` strings. Resolve relative config paths against
  the config file's directory (done in `mcpgw.config`).
- Open files with an explicit `encoding="utf-8"`.
- Data files are LF-only (`.gitattributes`), so hashes and byte-identical fixtures match on every
  OS. Write text with `\n`, never `os.linesep`.
- `os.fsync` needs a handle opened for writing. `os.replace` is the atomic rename on all platforms.
- Spawn upstream servers only through the MCP SDK's `stdio_client`; it resolves `.cmd` shims such
  as `npx` on Windows. Pass it a real file for stderr.
- Models run on CPU or Apple's MPS backend. Do not assume CUDA.

## Consequences
CI takes longer. Platform regressions are caught before merge.
