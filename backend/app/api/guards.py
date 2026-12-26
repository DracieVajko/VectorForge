"""ASGI guards that run before any route: host, origin and body size."""

from __future__ import annotations

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope["headers"]:
        if key == name:
            return value.decode("latin-1")
    return None


def _host_name(value: str) -> str:
    """Host without the port; IPv6 literals keep their brackets."""
    if value.startswith("["):
        return value.partition("]")[0] + "]"
    return value.partition(":")[0].lower()


class LocalRequestGuard:
    """Refuse requests that did not come from the desktop window.

    A website can point its own domain name at 127.0.0.1 (DNS rebinding). The
    browser then sends that name in ``Host``, so only loopback names are
    accepted. ``Origin`` must be one of the desktop origins when present. Both
    are extra layers: every API call still needs the session token.
    """

    def __init__(self, app: ASGIApp, hosts: frozenset[str] | None, origins: frozenset[str]) -> None:
        self.app = app
        self.hosts = hosts  # None: any host (explicit LAN mode)
        self.origins = origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            if self.hosts is not None and _host_name(_header(scope, b"host") or "") not in self.hosts:
                response = JSONResponse(
                    {"detail": "unexpected Host header", "code": "forbidden"}, status_code=403
                )
                await response(scope, receive, send)
                return
            origin = _header(scope, b"origin")
            # Preflights are answered by the CORS layer, which says no by itself.
            if origin is not None and scope["method"] != "OPTIONS" and origin not in self.origins:
                response = JSONResponse(
                    {"detail": "unexpected Origin header", "code": "forbidden"}, status_code=403
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


class _BodyTooLargeError(Exception):
    pass


class BodyLimit:
    """Stop reading a request as soon as it is larger than ``limit`` bytes."""

    def __init__(self, app: ASGIApp, limit: int) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        response = JSONResponse(
            {"detail": "request body too large", "code": "too_large"}, status_code=413
        )
        declared = _header(scope, b"content-length") or ""
        if declared.isdigit() and int(declared) > self.limit:
            await response(scope, receive, send)
            return

        seen = 0
        exceeded = False
        replaced = False

        async def limited_receive() -> Message:
            nonlocal seen, exceeded
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.limit:
                    exceeded = True
                    raise _BodyTooLargeError
            return message

        async def guarded_send(message: Message) -> None:
            # The framework turns a failed read into its own 400 answer;
            # replace it so the caller learns the real reason.
            nonlocal replaced
            if exceeded:
                if not replaced:
                    replaced = True
                    await response(scope, receive, send)
                return
            await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except _BodyTooLargeError:
            if not replaced:
                await response(scope, receive, send)
