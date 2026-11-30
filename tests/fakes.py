"""Test doubles shared by the test modules."""

from __future__ import annotations


class RecordingRunner:
    """Records argv and extra env; fails when the argv mentions a name in `fail_on`."""

    def __init__(self, fail_on: str | None = None, code: int = 1):
        self.calls: list[tuple[list[str], dict[str, str] | None]] = []
        self.fail_on = fail_on
        self.code = code

    def __call__(self, argv: list[str], env: dict[str, str] | None = None) -> int:
        self.calls.append((argv, env))
        if self.fail_on and any(self.fail_on in part for part in argv):
            return self.code
        return 0
