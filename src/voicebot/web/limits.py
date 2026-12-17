"""Process-local web admission and body limits for the single-worker demo."""

from __future__ import annotations

import os
from collections import deque
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from ipaddress import ip_address
from urllib.parse import parse_qsl

from fastapi import HTTPException, Request
from python_multipart.exceptions import MultipartParseError
from starlette.datastructures import FormData
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import HTTPConnection


def positive_setting(name: str, default: int) -> int:
    """Load a positive integer limit and fail early on an invalid configuration."""
    value = int(os.environ.get(name, default))
    if value < 1:
        raise ValueError(f"{name} must be positive")
    return value


def client_ip(connection: HTTPConnection, trust_cloudflare: bool) -> str:
    """Get the socket peer, or the tunnel header from the trusted IPv4 loopback origin."""
    peer = connection.client.host if connection.client else "unknown"
    if peer == "127.0.0.1" and trust_cloudflare:
        values = connection.headers.getlist("cf-connecting-ip")
        if len(values) == 1 and "%" not in values[0]:
            try:
                address = ip_address(values[0].strip())
            except ValueError:
                pass
            else:
                return str(getattr(address, "ipv4_mapped", None) or address)
    return peer


@dataclass
class SlidingWindow:
    """Limit starts per key over a rolling window and bound the number of tracked keys."""

    limit: int
    seconds: int
    max_keys: int
    hits: dict[str, deque[float]] = field(default_factory=dict)

    def _prune(self, hits: deque[float], now: float) -> None:
        while hits and hits[0] <= now - self.seconds:
            hits.popleft()

    def expire(self, now: float) -> None:
        """Drop expired hits and release their keys."""
        for key, hits in list(self.hits.items()):
            self._prune(hits, now)
            if not hits:
                del self.hits[key]

    def allow(self, key: str, now: float) -> bool:
        """Record an allowed start without growing past the key or per-key caps."""
        hits = self.hits.get(key)
        if hits is None:
            if len(self.hits) >= self.max_keys:
                self.expire(now)
                if len(self.hits) >= self.max_keys:
                    return False
            hits = self.hits[key] = deque()
        self._prune(hits, now)
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True


class _MemoryMultipart(MultiPartParser):
    # Both Starlette attribute names are supported. A zero spool threshold disables size-based rollover.
    max_file_size = spool_max_size = 0


async def bounded_form(request: Request, limit: int, *, max_files: int = 0) -> FormData:
    """Read a bounded form without delegating untrusted uploads to disk-spooling request.form()."""
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            length = int(content_length)
        except ValueError:
            raise HTTPException(400, "Invalid body length") from None
        if length < 0:
            raise HTTPException(400, "Invalid body length")
        if length > limit:
            raise HTTPException(413, "Upload too large")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413, "Upload too large")
        body.extend(chunk)

    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type == "multipart/form-data":
        async def stream() -> AsyncGenerator[bytes, None]:
            yield bytes(body)
            yield b""

        parser = _MemoryMultipart(request.headers, stream(), max_files=max_files, max_fields=4)
        try:
            return await parser.parse()
        except (MultiPartException, MultipartParseError):
            raise HTTPException(400, "Invalid form") from None
    if content_type == "application/x-www-form-urlencoded":
        try:
            return FormData(parse_qsl(body.decode("utf-8"), keep_blank_values=True, max_num_fields=4))
        except ValueError:
            raise HTTPException(400, "Invalid form") from None
    raise HTTPException(415, "Expected form data")
