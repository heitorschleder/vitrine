"""Variables each showcase's compose file gets on top of the caller's environment."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping

from vitrine.http import Unreachable, call
from vitrine.state import State

# Prosa's containers reach the Ollama running on the host (Metal GPU on a Mac) here.
HOST_OLLAMA = "http://host.docker.internal:11434"
# Where the shopper's browser loads Prosa's chat widget; Balaio's storefront embeds it (balaio ADR 0014).
PROSA_WIDGET = "http://127.0.0.1:8611/widget/widget.js"


def host_ollama_up() -> bool:
    try:
        status, _ = call("GET", "http://localhost:11434/api/tags", timeout=2)
    except Unreachable:
        return False
    return status == 200


def stack_env(
    key: str,
    state: State,
    environ: Mapping[str, str],
    ollama_up: Callable[[], bool] = host_ollama_up,
    starting: Collection[str] = (),
) -> dict[str, str]:
    """`starting` holds the keys of every showcase this run brings up."""
    if key == "market":
        env = {"VINTEM_WEBHOOK_SECRET": state.data["webhook"]["secret"]}
        if "assist" in starting and "PROSA_WIDGET_URL" not in environ:
            env["PROSA_WIDGET_URL"] = PROSA_WIDGET
        return env
    if key == "assist" and "OLLAMA_URL" not in environ and ollama_up():
        return {"OLLAMA_URL": HOST_OLLAMA}
    return {}
