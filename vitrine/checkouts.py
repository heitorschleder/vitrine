"""Where the showcase repositories are checked out: side by side with this one by default."""

from __future__ import annotations

import os
from pathlib import Path

from vitrine.compose import Runner
from vitrine.stacks import Stack

GITHUB = "https://github.com/heitorschleder"


class MissingCheckout(RuntimeError):
    def __init__(self, repo: str, root: Path):
        super().__init__(
            f"{repo} not found in {root}. "
            "Run ./demo clone, or set VITRINE_CHECKOUTS to the folder that holds it."
        )


class CloneError(RuntimeError):
    pass


def default_root() -> Path:
    configured = os.environ.get("VITRINE_CHECKOUTS")
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(__file__).resolve().parent.parent.parent


def _is_checkout(path: Path) -> bool:
    return (path / "compose.yaml").is_file()


def find_checkouts(root: Path, stacks: list[Stack]) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for stack in stacks:
        path = root / stack.repo
        if not _is_checkout(path):
            raise MissingCheckout(stack.repo, root)
        found[stack.key] = path
    return found


def clone_missing(root: Path, stacks: list[Stack], runner: Runner) -> list[str]:
    cloned: list[str] = []
    for stack in stacks:
        path = root / stack.repo
        if _is_checkout(path):
            continue
        if runner(["git", "clone", f"{GITHUB}/{stack.repo}.git", str(path)], None) != 0:
            raise CloneError(
                f"git clone of {stack.repo} failed; check that you can read {GITHUB}/{stack.repo}"
            )
        cloned.append(stack.repo)
    return cloned
