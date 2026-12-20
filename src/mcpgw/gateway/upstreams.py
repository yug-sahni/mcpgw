"""Long-lived connections to upstream servers, used to forward ``call_tool``.

Each connection lives in its own task, because the SDK's transports must be opened and closed in
the same task. Callers share the session; a semaphore caps concurrent calls per upstream. A failed
connection is dropped and reopened once on the next call.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any, Protocol

import anyio
from anyio.abc import TaskGroup, TaskStatus

from mcpgw.config import Config, resolve_secret_env
from mcpgw.contracts.errors import GatewayError, ToolErrorCode
from mcpgw.ingestion.session import Connector, connect_mcp


class CallableSession(Protocol):
    async def call_tool(
        self, name: str, arguments: dict[str, Any], timeout_s: float | None = None
    ) -> Any: ...


class UpstreamError(GatewayError):
    code = ToolErrorCode.UPSTREAM_UNAVAILABLE


class _Connection:
    def __init__(self) -> None:
        self.session: CallableSession | None = None
        self.stop = anyio.Event()
        self.closed = anyio.Event()


class UpstreamPool:
    def __init__(
        self,
        config: Config,
        task_group: TaskGroup,
        *,
        connector: Connector = connect_mcp,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self.config = config
        self._tg = task_group
        self._connector = connector
        self._env = os.environ if env is None else env
        self._conns: dict[str, _Connection] = {}
        self._locks: dict[str, anyio.Lock] = {}
        self._limits: dict[str, anyio.Semaphore] = {}

    async def _run(self, alias: str, conn: _Connection, *, task_status: TaskStatus[None]) -> None:
        upstream = self.config.upstream(alias)
        mapping = upstream.env if upstream.transport == "stdio" else upstream.headers_env
        secrets = resolve_secret_env(mapping, self._env)
        try:
            async with self._connector(upstream, secrets, self.config.timeout_for(upstream)) as s:
                conn.session = s  # type: ignore[assignment]
                task_status.started()
                await conn.stop.wait()
        finally:
            conn.session = None
            conn.closed.set()

    async def _session(self, alias: str) -> CallableSession:
        lock = self._locks.setdefault(alias, anyio.Lock())
        async with lock:
            conn = self._conns.get(alias)
            if conn is not None and conn.session is not None:
                return conn.session
            conn = _Connection()
            try:
                with anyio.fail_after(self.config.timeout_for(self.config.upstream(alias))):
                    await self._tg.start(self._run, alias, conn)
            except GatewayError:
                raise
            except Exception as e:
                raise UpstreamError(f"cannot connect to upstream {alias!r}: {e}") from e
            self._conns[alias] = conn
            assert conn.session is not None
            return conn.session

    async def _drop(self, alias: str) -> None:
        conn = self._conns.pop(alias, None)
        if conn is not None:
            conn.stop.set()

    async def call(self, alias: str, name: str, arguments: dict[str, Any]) -> Any:
        """Call ``name`` on upstream ``alias``. Retries once on a fresh connection."""
        timeout = self.config.gateway.call_timeout_s
        limit = self._limits.setdefault(
            alias, anyio.Semaphore(self.config.gateway.per_upstream_concurrency)
        )
        async with limit:
            for attempt in (1, 2):
                session = await self._session(alias)
                try:
                    with anyio.fail_after(timeout):
                        return await session.call_tool(name, arguments, timeout)
                except TimeoutError as e:
                    raise UpstreamError(
                        f"upstream {alias!r} did not answer within {timeout:g}s",
                        code=ToolErrorCode.UPSTREAM_TIMEOUT,
                    ) from e
                except Exception as e:
                    await self._drop(alias)
                    if attempt == 2:
                        raise UpstreamError(f"upstream {alias!r} failed: {e}") from e
        raise AssertionError("unreachable")  # pragma: no cover

    async def aclose(self) -> None:
        for alias in list(self._conns):
            await self._drop(alias)
