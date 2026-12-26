"""Outgoing network policy: the only door from the sidecar to the internet.

Rules, enforced here and not in the UI:

- "Offline mode" (Settings -> Privacy) refuses every connection that leaves
  this computer. Servers on the loopback interface are not the internet.
- Downloads use HTTPS only, also after redirects.
- A download address must resolve to public hosts, so a manipulated catalog
  cannot make the sidecar read routers or other machines in the local network.
"""

from __future__ import annotations

import ipaddress
import socket
import ssl
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

import certifi

Resolver = Callable[[str, int], list[str]]


class NetworkError(OSError):
    """The address is not allowed."""


class OfflineModeError(NetworkError):
    """Offline mode is on, so the connection was not made."""


_offline: Callable[[], bool] = lambda: False


def set_offline_policy(check: Callable[[], bool]) -> None:
    """Install the callable that answers "is offline mode on?"."""
    global _offline
    _offline = check


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def ensure_online(url: str) -> None:
    """Raise when offline mode forbids a connection to ``url``."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if _offline() and not _is_loopback(host):
        raise OfflineModeError("offline mode is on; no connection was made")


def _resolve(host: str, port: int) -> list[str]:
    return [str(info[4][0]) for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def ensure_public_https(url: str, resolver: Resolver = _resolve) -> None:
    """Raise unless ``url`` is HTTPS and every address of its host is public.

    The name is resolved again when the connection is made, so a hostile DNS
    server could still answer differently the second time. TLS certificate
    checks and the SHA-256 of the catalog cover that remaining case.
    """
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise NetworkError(f"only https addresses are allowed: {url!r}")
    if parts.username or parts.password:
        raise NetworkError("addresses with a user name or password are not allowed")
    try:
        addresses = resolver(parts.hostname, parts.port or 443)
    except OSError as exc:
        raise NetworkError(f"host {parts.hostname!r} was not found") from exc
    for address in addresses:
        if not ipaddress.ip_address(address.split("%", 1)[0]).is_global:
            raise NetworkError(f"host {parts.hostname!r} is not on the public internet")


class _GuardedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        ensure_online(newurl)
        ensure_public_https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_download(request: urllib.request.Request, timeout: float) -> Any:
    """Open a download after checking the policy, redirects included."""
    ensure_online(request.full_url)
    ensure_public_https(request.full_url)
    # The packaged macOS and Linux programs do not know where the system keeps
    # its certificates, so the certifi list is loaded in addition.
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    opener = urllib.request.build_opener(
        _GuardedRedirects(), urllib.request.HTTPSHandler(context=context)
    )
    return opener.open(request, timeout=timeout)
