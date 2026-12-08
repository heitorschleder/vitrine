"""The showcases, where their checkouts live and how to tell they are up."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Stack:
    key: str
    repo: str
    title: str
    needs: tuple[str, ...]
    urls: tuple[tuple[str, str], ...]
    health: tuple[str, ...]
    # One-shot services nothing depends on; they run to completion after the others are healthy.
    jobs: tuple[str, ...] = ()
    # Services `./demo up --lite` leaves out to save memory; nothing else in the stack depends on them.
    optional: tuple[str, ...] = ()
    # Labels in `urls` served by those services, left out of the addresses when they are not running.
    optional_urls: tuple[str, ...] = ()

    def addresses(self, lite: bool = False) -> tuple[tuple[str, str], ...]:
        if not lite:
            return self.urls
        return tuple((label, url) for label, url in self.urls if label not in self.optional_urls)


# In start order: a showcase comes after everything it needs and after the ones it is wired to when they
# start in the same run (Talão before Balaio, whose orders service gets TALAO_URL).
STACKS: dict[str, Stack] = {
    "pay": Stack(
        key="pay",
        repo="vintem",
        title="Vintém (payments)",
        needs=(),
        urls=(
            ("Merchant dashboard", "http://localhost:8412"),
            ("Payments API", "http://localhost:8411"),
            ("Ledger API", "http://localhost:8410"),
            ("Wallet API", "http://localhost:8413"),
            ("Grafana", "http://127.0.0.1:3410"),
        ),
        health=(
            "http://localhost:8410/actuator/health",
            "http://localhost:8411/actuator/health",
        ),
        # Checked against vintem's compose.yaml: only grafana depends on the other two, and no service on
        # them. Re-check when that file adds a depends_on.
        optional=("tempo", "prometheus", "grafana"),
        optional_urls=("Grafana",),
    ),
    "fiscal": Stack(
        key="fiscal",
        repo="talao",
        title="Talão (invoices)",
        needs=(),
        urls=(("Invoices API", "http://127.0.0.1:8430"),),
        health=("http://127.0.0.1:8430/actuator/health",),
    ),
    "market": Stack(
        key="market",
        repo="balaio",
        title="Balaio (marketplace)",
        needs=("pay",),
        urls=(
            ("Storefront", "http://localhost:8423"),
            ("Seller dashboard", "http://localhost:8423/seller"),
            ("Catalog API", "http://localhost:8420"),
            ("Orders API", "http://localhost:8421"),
            ("Shipping API", "http://localhost:8422"),
        ),
        health=(
            "http://localhost:8420/actuator/health",
            "http://localhost:8421/actuator/health",
            "http://localhost:8422/actuator/health",
        ),
    ),
    "assist": Stack(
        key="assist",
        repo="prosa",
        title="Prosa (support assistant)",
        needs=("pay", "market"),
        urls=(
            ("Operator console", "http://127.0.0.1:8611/console/"),
            ("Agent API", "http://127.0.0.1:8611"),
            ("Knowledge API", "http://127.0.0.1:8610"),
        ),
        health=(
            "http://127.0.0.1:8610/health",
            "http://127.0.0.1:8611/health",
        ),
        jobs=("ingest",),
    ),
}


class UnknownShowcase(ValueError):
    def __init__(self, name: str):
        super().__init__(f"unknown showcase '{name}'; choose pay, fiscal, market, assist or all")


def resolve(names: list[str]) -> list[Stack]:
    """The named showcases plus what they need, each once, in the start order of STACKS."""
    wanted = list(STACKS) if "all" in names else names
    ordered: list[Stack] = []

    def visit(name: str) -> None:
        if name not in STACKS:
            raise UnknownShowcase(name)
        stack = STACKS[name]
        for dependency in stack.needs:
            visit(dependency)
        if stack not in ordered:
            ordered.append(stack)

    for name in wanted:
        visit(name)
    start_order = list(STACKS)
    return sorted(ordered, key=lambda stack: start_order.index(stack.key))
