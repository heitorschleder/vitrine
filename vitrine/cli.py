"""./demo: start, stop, check and seed the showcases."""

from __future__ import annotations

import argparse
import os
from collections.abc import Callable, Mapping
from pathlib import Path

from vitrine.checkouts import CloneError, MissingCheckout, clone_missing, default_root, find_checkouts
from vitrine.compose import Compose, ComposeError, Runner, default_runner
from vitrine.environment import host_ollama_up, stack_env
from vitrine.http import Unreachable, is_up, wait_healthy
from vitrine.journey import run_journey
from vitrine.seed import SeedError, seed_market, seed_pay
from vitrine.stacks import STACKS, Stack, UnknownShowcase, resolve
from vitrine.state import State, StateError
from vitrine.wiring import WiringError, ensure_webhook

PAYMENTS = "http://localhost:8411"
HEALTH_TIMEOUT_S = 180
SAMPLE_CREDENTIALS = {
    "pay": [
        "Dashboard sign-in: owner@padaria.example / sandbox-owner-1"
        " (viewer: viewer@padaria.example / sandbox-viewer-1)",
        "Payments API key: vk_test_SamplePadariaCentralSandbox00001",
    ],
    "market": [
        "Seller sign-in key: bk_test_SampleCasaAromaSandbox0000000001",
        "Courier key: ck_test_SampleCourierJoaoSandbox00000001",
    ],
    "assist": ["Operator token: sandbox-operator-token"],
}


def _say(line: str) -> None:
    # Flushed, so lines stay in order with docker compose's output when redirected to a file.
    print(line, flush=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="./demo", description="Run the Vintém, Talão, Balaio and Prosa showcases."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    names = {"nargs": "*", "default": ["all"], "metavar": "pay|fiscal|market|assist|all"}
    up = commands.add_parser("up", help="start the showcases (and what they need), wire and seed them")
    up.add_argument("names", **names)
    up.add_argument("--build", action="store_true", help="rebuild the images first (after pulling new code)")
    up.add_argument(
        "--lite", action="store_true", help="leave out Vintém's Grafana, Tempo and Prometheus to save memory"
    )
    down = commands.add_parser("down", help="stop the showcases, last started first")
    down.add_argument("names", **names)
    down.add_argument("--volumes", action="store_true", help="also delete their data")
    commands.add_parser("status", help="which showcases answer, and their addresses")
    commands.add_parser("seed", help="create another round of sample activity").add_argument("names", **names)
    commands.add_parser("clone", help="clone the showcase repositories that are missing")
    commands.add_parser(
        "journey", help="buy, pay from the wallet, ship, track, refund through Prosa; check every step"
    )
    return parser


def main(
    argv: list[str] | None = None,
    *,
    compose: Compose | None = None,
    root: Path | None = None,
    state_path: Path | None = None,
    ensure: Callable[[str, State], str] = ensure_webhook,
    seeders: Mapping[str, Callable[[State], list[str]]] | None = None,
    wait: Callable[..., list[str]] = wait_healthy,
    environ: Mapping[str, str] | None = None,
    ollama_up: Callable[[], bool] = host_ollama_up,
    out: Callable[[str], None] = _say,
    runner: Runner = default_runner,
    journey: Callable[[Callable[[str], None]], int] = run_journey,
) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exit_:
        return 0 if exit_.code == 0 else 2
    compose = compose or Compose(runner)
    root = root or default_root()
    state = State(state_path or Path(__file__).resolve().parent.parent / ".vitrine" / "state.json")
    try:
        state.load()
    except StateError as error:
        out(str(error))
        return 1
    seeders = seeders if seeders is not None else {"pay": seed_pay, "market": seed_market}
    environ = os.environ if environ is None else environ

    try:
        if args.command == "clone":
            cloned = clone_missing(root, list(STACKS.values()), runner)
            out(
                f"Cloned {', '.join(cloned)} into {root}"
                if cloned
                else f"All showcases are already in {root}"
            )
            return 0
        if args.command == "journey":
            return journey(out)
        if args.command == "status":
            _status(list(STACKS.values()), out)
            return 0
        if args.command == "down":
            return _down(args.names, args.volumes, compose, root, state, out)
        stacks = resolve(args.names)
        if args.command == "seed":
            if "all" in args.names:
                # The default: every showcase that has sample activity (Prosa has none).
                return _seed([s for s in stacks if s.key in seeders], seeders, state, out)
            return _seed([s for s in stacks if s.key in args.names], seeders, state, out)
        return _up(
            stacks,
            args.build,
            args.lite,
            compose,
            root,
            state,
            ensure,
            seeders,
            wait,
            environ,
            ollama_up,
            out,
        )
    except (UnknownShowcase, MissingCheckout) as error:
        out(str(error))
        return 2
    except CloneError as error:
        out(str(error))
        return 1


def _up(stacks, build, lite, compose, root, state, ensure, seeders, wait, environ, ollama_up, out) -> int:
    checkouts = find_checkouts(root, stacks)
    for stack in stacks:
        out(f"Starting {stack.title} from {checkouts[stack.key]}")
        try:
            if stack.key == "market":
                ensure(PAYMENTS, state)
            env = stack_env(stack.key, state, environ, ollama_up, starting=[s.key for s in stacks])
            if "OLLAMA_URL" in env:
                out("Using the Ollama running on this machine (set OLLAMA_URL to choose another)")
            skip = stack.optional if lite else ()
            compose.up(checkouts[stack.key], env, build=build, jobs=stack.jobs, skip=skip)
            if skip:
                # A previous full run may have started them; lite is meant to free their memory.
                compose.stop(checkouts[stack.key], skip)
        except (ComposeError, WiringError, Unreachable) as error:
            out(f"{stack.title} did not start: {error}")
            return 1
        except (KeyError, TypeError) as error:
            out(f"{stack.title} did not start: unexpected answer from Vintém's webhook API ({error!r})")
            return 1

    down = wait([url for stack in stacks for url in stack.health], timeout_s=HEALTH_TIMEOUT_S)
    if down:
        out("Not answering from this machine: " + ", ".join(down))
        return 1

    seedable = [s for s in stacks if s.key in seeders]
    to_seed = [s for s in seedable if s.key not in state.data.get("seeded", [])]
    if to_seed:
        code = _seed(to_seed, seeders, state, out)
        if code:
            return code
    elif seedable:
        out("Sample activity already created; ./demo seed adds more.")
    _print_addresses(stacks, state, out, lite)
    return 0


def _seed(stacks: list[Stack], seeders, state: State, out) -> int:
    for stack in stacks:
        if stack.key not in seeders:
            out(f"{stack.title} has no sample activity to create.")
            continue
        try:
            for line in seeders[stack.key](state):
                out(line)
        except (SeedError, Unreachable) as error:
            out(f"Sample activity for {stack.title} failed: {error}")
            return 1
        except (KeyError, TypeError, IndexError) as error:
            out(f"Sample activity for {stack.title} failed: unexpected answer ({error!r})")
            return 1
        seeded = state.data.setdefault("seeded", [])
        if stack.key not in seeded:
            seeded.append(stack.key)
        state.save()
    return 0


def _down(names: list[str], volumes: bool, compose: Compose, root: Path, state: State, out) -> int:
    stacks = list(STACKS.values()) if "all" in names else [STACKS[n] for n in names if _known(n)]
    for stack in reversed(stacks):
        checkout = root / stack.repo
        if not (checkout / "compose.yaml").is_file():
            out(f"{stack.repo} not found in {root}; nothing to stop")
            continue
        out(f"Stopping {stack.title}")
        try:
            compose.down(checkout, volumes)
        except ComposeError as error:
            out(str(error))
            return 1
        if volumes:
            # Its data is gone, so is what the state file says about it.
            seeded = state.data.get("seeded", [])
            if stack.key in seeded:
                seeded.remove(stack.key)
            if stack.key == "pay":
                state.data.pop("webhook", None)
            if stack.key == "market":
                state.data.pop("sample_order", None)
            if not state.data.get("seeded"):
                state.data.pop("seeded", None)
            # Saved per showcase: if a later one fails to stop, this one's data is still gone.
            state.save()
    return 0


def _known(name: str) -> bool:
    if name not in STACKS:
        raise UnknownShowcase(name)
    return True


def _status(stacks: list[Stack], out) -> None:
    for stack in stacks:
        up = all(is_up(url) for url in stack.health)
        out(f"{stack.title}: {'up' if up else 'down'}")
        if up:
            for label, url in stack.urls:
                out(f"  {label:<20} {url}")


def _print_addresses(stacks: list[Stack], state: State, out, lite: bool = False) -> None:
    out("")
    for stack in stacks:
        out(stack.title)
        for label, url in stack.addresses(lite):
            out(f"  {label:<20} {url}")
        for line in SAMPLE_CREDENTIALS.get(stack.key, []):
            out(f"  {line}")
    order = state.data.get("sample_order")
    if order and any(stack.key == "assist" for stack in stacks):
        out("")
        out(f'Ask Prosa in the operator console: "Where is order {order}?"')
