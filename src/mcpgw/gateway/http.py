"""Serve the gateway over streamable HTTP (open decision Q7).

Binds to 127.0.0.1 by default. If ``MCPGW_AUTH_TOKEN`` is set, every request must carry
``Authorization: Bearer <token>``. Listening on any other address without a token is refused,
so the gateway is never exposed to a network unauthenticated by accident.
"""

from __future__ import annotations

import hmac
import ipaddress
from typing import Any

from mcpgw.contracts.errors import ConfigError

TOKEN_ENV = "MCPGW_AUTH_TOKEN"


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class BearerAuth:
    """ASGI middleware: 401 for HTTP requests without the right bearer token."""

    def __init__(self, app: Any, token: str) -> None:
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            headers = dict(scope.get("headers") or [])
            given = headers.get(b"authorization", b"")
            if not hmac.compare_digest(given, self.expected):
                await send(
                    {
                        "type": "http.response.start",
                        "status": 401,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"www-authenticate", b"Bearer"),
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": b'{"error":"unauthorized"}'})
                return
        await self.app(scope, receive, send)


def build_http_app(server: Any, *, host: str, path: str, token: str | None) -> Any:
    if not is_loopback(host) and not token:
        raise ConfigError(
            f"refusing to serve on {host} without authentication: set {TOKEN_ENV} or use 127.0.0.1"
        )
    app = server.streamable_http_app(streamable_http_path=path, host=host)
    return BearerAuth(app, token) if token else app


async def serve_http(server: Any, *, host: str, port: int, path: str, token: str | None) -> None:
    import uvicorn

    app = build_http_app(server, host=host, path=path, token=token)
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    await uvicorn.Server(config).serve()
