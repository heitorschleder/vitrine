"""Runs `docker compose` against one showcase checkout, always naming its project directory."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

Runner = Callable[[list[str], "dict[str, str] | None"], int]
Lister = Callable[[list[str], "dict[str, str] | None"], str]


def default_runner(argv: list[str], env: dict[str, str] | None = None) -> int:
    return subprocess.run(argv, env=os.environ | (env or {}), check=False).returncode


def default_lister(argv: list[str], env: dict[str, str] | None = None) -> str:
    result = subprocess.run(argv, env=os.environ | (env or {}), check=False, capture_output=True, text=True)
    if result.returncode != 0:
        raise ComposeError(f"{' '.join(argv[:2])} config failed: {result.stderr.strip()}")
    return result.stdout


class ComposeError(RuntimeError):
    pass


class Compose:
    def __init__(self, runner: Runner = default_runner, lister: Lister = default_lister):
        self._run = runner
        self._list = lister

    def up(
        self,
        checkout: Path,
        env: dict[str, str],
        build: bool = False,
        jobs: tuple[str, ...] = (),
        skip: tuple[str, ...] = (),
    ) -> None:
        """Starts the project and waits until it is healthy, then runs its one-shot jobs to completion.

        `--wait` treats a container that exits as a failure, even with code 0, unless another service
        depends on it. Jobs nothing depends on (Prosa's ingest) are left out of the wait and run after.
        Services in `skip` are not started at all; nothing else may depend on them.
        """
        build_flag = ["--build"] if build else []
        services: list[str] = []
        if jobs or skip:
            listed = self._list([*self._base(checkout), "config", "--services"], env).split()
            services = [service for service in listed if service not in jobs and service not in skip]
        self._compose(checkout, "up", ["up", "-d", *build_flag, "--wait", *services], env)
        for job in jobs:
            code = self._run(
                [*self._base(checkout), "up", "--no-deps", *build_flag, "--exit-code-from", job, job], env
            )
            if code != 0:
                raise ComposeError(f"{job} failed in {checkout.name} (exit {code})")

    def stop(self, checkout: Path, services: tuple[str, ...]) -> None:
        self._compose(checkout, "stop", ["stop", *services], None)

    def down(self, checkout: Path, volumes: bool) -> None:
        self._compose(checkout, "down", ["down", "-v"] if volumes else ["down"], None)

    @staticmethod
    def _base(checkout: Path) -> list[str]:
        return [
            "docker",
            "compose",
            "--project-directory",
            str(checkout),
            "-f",
            str(checkout / "compose.yaml"),
        ]

    def _compose(self, checkout: Path, verb: str, args: list[str], env: dict[str, str] | None) -> None:
        code = self._run([*self._base(checkout), *args], env)
        if code != 0:
            raise ComposeError(f"docker compose {verb} failed in {checkout.name} (exit {code})")
