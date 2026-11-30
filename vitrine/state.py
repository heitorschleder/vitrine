"""What earlier runs did: the webhook secret Balaio was started with and which showcases are seeded."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


class StateError(RuntimeError):
    pass


class State:
    def __init__(self, path: Path):
        self.path = path
        self.data: dict[str, Any] = {}

    def load(self) -> None:
        if not self.path.exists():
            self.data = {}
            return
        try:
            data = json.loads(self.path.read_text())
        except ValueError as error:
            raise StateError(self._broken(f"is not valid JSON ({error})")) from error
        if not isinstance(data, dict):
            raise StateError(self._broken("does not hold a JSON object"))
        self.data = data

    def _broken(self, problem: str) -> str:
        return (
            f"{self.path} {problem}. Delete it to start over: the next ./demo up registers a new "
            "webhook endpoint and creates the sample activity again."
        )

    def save(self) -> None:
        # The file holds a webhook signing secret: owner-only, and replaced atomically.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".state-")
        try:
            with os.fdopen(fd, "w") as handle:
                json.dump(self.data, handle, indent=2)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
