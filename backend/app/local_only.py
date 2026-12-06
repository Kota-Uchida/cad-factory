"""Reject requests that do not come from this machine (SECURITY.md).

The backend has no authentication and lets the caller run AI agents that execute code, so by
default only loopback clients may use it — whatever address uvicorn was bound to. Set
``ALLOW_REMOTE=true`` to serve other machines (only on a network you trust).
"""

from __future__ import annotations

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOCAL = {"127.0.0.1", "::1", "localhost", "testclient"}


def is_local(host: str | None) -> bool:
    return bool(host) and (host in LOCAL or host.startswith(("127.", "::ffff:127.")))


class LocalOnlyMiddleware:
    def __init__(self, app: ASGIApp, allow_remote: bool = False) -> None:
        self.app = app
        self.allow_remote = allow_remote

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket") and not self.allow_remote:
            client = scope.get("client")
            if not is_local(client[0] if client else None):
                if scope["type"] == "http":
                    msg = ("CadFactory only serves this machine. Set ALLOW_REMOTE=true to "
                           "allow other clients (no authentication: see SECURITY.md).")
                    await PlainTextResponse(msg, status_code=403)(scope, receive, send)
                else:
                    await send({"type": "websocket.close", "code": 1008})
                return
        await self.app(scope, receive, send)
