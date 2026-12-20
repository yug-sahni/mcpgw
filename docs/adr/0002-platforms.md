# ADR 0002: Supported platforms

Status: accepted. Date: 2026-12-20. Resolves SRS open decision Q13.

## Decision
- macOS and Linux are supported for development and for running the gateway. Windows is not
  supported.
- CI runs the full check on `ubuntu-latest` (Python 3.11 and 3.12) and `macos-latest`
  (Python 3.12). A change is not mergeable unless every job passes.

## Reasons
The team agreed not to support Windows (proposed by Developer 2). It would add CI time and
Windows-only fixes that neither developer needs.

## Rules for code
- Use `pathlib`, and open files with an explicit `encoding="utf-8"`.
- Data files are LF-only (`.gitattributes`), so hashes and byte-identical fixtures match.
- `os.replace` is the atomic rename.
- Models run on CPU or Apple's MPS backend. Do not assume CUDA.

## Consequences
Code may rely on POSIX behaviour. If Windows is needed later, reopen this decision and add a CI
job first.
