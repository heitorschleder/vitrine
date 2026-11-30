"""Runs `docker compose` against one showcase checkout, always naming its project directory."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

Runner = Callable[[list[str], "dict[str, str] | None"], int]


def default_runner(argv: list[str], env: dict[str, str] | None = None) -> int:
    return subprocess.run(argv, env=os.environ | (env or {}), check=False).returncode


class ComposeError(RuntimeError):
    pass


class Compose:
    def __init__(self, runner: Runner = default_runner):
        self._run = runner

    def up(self, checkout: Path, env: dict[str, str], services: list[str] | None = None) -> None:
        self._compose(checkout, "up", ["up", "-d", "--build", "--wait", *(services or [])], env)

    def down(self, checkout: Path, volumes: bool) -> None:
        self._compose(checkout, "down", ["down", "-v"] if volumes else ["down"], None)

    def _compose(self, checkout: Path, verb: str, args: list[str], env: dict[str, str] | None) -> None:
        argv = [
            "docker",
            "compose",
            "--project-directory",
            str(checkout),
            "-f",
            str(checkout / "compose.yaml"),
        ]
        code = self._run([*argv, *args], env)
        if code != 0:
            raise ComposeError(f"docker compose {verb} failed in {checkout.name} (exit {code})")
