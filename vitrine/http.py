"""A small JSON-over-HTTP client on the standard library."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any


class Unreachable(RuntimeError):
    def __init__(self, url: str, reason: object):
        super().__init__(f"{url} is unreachable ({reason})")
        self.url = url


def call(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: object | None = None,
    timeout: float = 10,
) -> tuple[int, Any]:
    """Sends the request and returns (status, parsed JSON or None). Error statuses are returned, not raised."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method, headers=dict(headers or {}))
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, _parse(response.read())
    except urllib.error.HTTPError as error:
        with error:
            return error.code, _parse(error.read())
    except (urllib.error.URLError, OSError) as error:
        raise Unreachable(url, getattr(error, "reason", error)) from error


def _parse(raw: bytes) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return raw.decode(errors="replace")


def wait_healthy(urls: list[str], timeout_s: float, sleep: Callable[[float], None] = time.sleep) -> list[str]:
    """Polls each URL once a second until all answer 2xx or the time is up; returns those still down."""
    down = list(urls)
    for _ in range(max(1, int(timeout_s))):
        down = [url for url in down if not _is_up(url)]
        if not down:
            return []
        sleep(1.0)
    return down


def _is_up(url: str) -> bool:
    try:
        status, _ = call("GET", url, timeout=2)
    except Unreachable:
        return False
    return 200 <= status < 300
