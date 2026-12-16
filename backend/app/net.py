"""Outbound requests for saved links: never to this server's own network.

Anyone who can save a link (members, extension tokens, and Deeper research following what a save mentions) chooses
the URLs Scrollback fetches. Without a check, a link to http://127.0.0.1:…, http://db:5432, a router admin page or a
cloud metadata address (169.254.169.254) would be fetched from inside your network and summarised into a library.
`guard_request` is an httpx request hook, so it runs on every redirect hop too.

To save pages from your own LAN on purpose, set ALLOW_PRIVATE_URLS=true in backend/.env (or .env with Docker).
"""
from __future__ import annotations

import ipaddress
import os
import socket

import httpx

PRIVATE_URL_MESSAGE = ("That link points to a private or local network address, which Scrollback doesn't fetch. "
                       "To save pages from your own network, set ALLOW_PRIVATE_URLS=true in the server's .env.")


class PrivateAddress(httpx.RequestError):
    """A request to a non-public address, refused before connecting."""


def private_urls_allowed() -> bool:
    """ALLOW_PRIVATE_URLS, from the environment or backend/.env (via Settings)."""
    if os.environ.get("ALLOW_PRIVATE_URLS", "").strip():
        return os.environ["ALLOW_PRIVATE_URLS"].strip().lower() in ("1", "true", "yes", "on")
    from app.config import get_settings

    return bool(get_settings().allow_private_urls)


def _is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%", 1)[0])
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


def is_public_host(host: str) -> bool:
    """True when every address `host` resolves to is a public one. Unresolvable hosts count as public here: the
    request then fails with the usual "couldn't be found" message."""
    host = host.strip("[]")
    try:
        return _is_public(host)
    except ValueError:
        pass  # a name, not an address literal
    if host.lower() in ("localhost", "localhost.localdomain") or host.lower().endswith((".localhost", ".local",
                                                                                         ".internal")):
        return False
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        return True
    return all(_is_public(info[4][0]) for info in infos)


def guard_request(request: httpx.Request) -> None:
    if private_urls_allowed():
        return
    if not is_public_host(request.url.host):
        raise PrivateAddress(PRIVATE_URL_MESSAGE, request=request)


def guarded_client(**kwargs) -> httpx.Client:
    """An httpx.Client that refuses private addresses (each redirect hop included)."""
    hooks = kwargs.pop("event_hooks", {}) or {}
    hooks = {**hooks, "request": [guard_request, *hooks.get("request", [])]}
    return httpx.Client(event_hooks=hooks, **kwargs)
