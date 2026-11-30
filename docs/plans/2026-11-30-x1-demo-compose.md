# X1 One-command demo (Vitrine) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One command brings up any showcase (Pay = vintem, Market = balaio, Assist = prosa) or all three wired together, with the Vintém→Balaio webhook registered and sample activity created, so every dashboard has something to show.

**Architecture:** New private repo `vitrine` with a stdlib-only Python 3 CLI `./demo`. It runs each showcase's own `compose.yaml` as its own compose project (`docker compose --project-directory <checkout> up -d --build --wait`) in dependency order, wires them over `host.docker.internal` (the defaults the repos already use), and keeps a local state file (`.vitrine/state.json`, gitignored) so repeated runs reuse the webhook secret and do not re-seed. A single merged compose file was rejected: vintem and balaio both define `postgres` and `kafka`, and compose `include` fails on duplicate service names (ADR 0001).

**Tech Stack:** Python 3.11+ stdlib (argparse, subprocess, urllib, json, unittest), Docker Compose v2.20+, ruff in CI.

**Spec:** `docs/superpowers/specs/2026-11-29-portfolio-roadmap-design.md` (§3 "tudo local", §5 infra), backlog item X1.

## Global Constraints

- Everything local; no cloud, no paid services. `ASSIST_PROVIDER=claude` stays opt-in via prosa's own env.
- Public text in English; README states "Built with AI under the direction and review of Heitor Schleder".
- Repo created private from `repo-template`. No secrets created, nothing published.
- Sample data is labeled sample; descriptions created by the seed say "(sample)".
- Never touch containers of other compose projects; every compose call names its project directory.
- Money in integer minor units in every request body.

## Review Focus

- Running `./demo up` twice → no second webhook endpoint, no second seed, same secret; balaio `orders` not recreated without reason. (Task 3 test `test_reuses_endpoint_from_state`, Task 5 test `test_up_twice_seeds_once`.)
- Vintém volume reset (`down --volumes` on vintem only) → state's endpoint id no longer exists → a new endpoint is created, stale ones with the same URL deleted, balaio restarted with the new secret. (Task 3 `test_recreates_when_state_endpoint_missing`.)
- A checkout missing → clear message naming the repo and `./demo clone`, exit 2, nothing started. (Task 2 `test_missing_checkout_is_reported`.)
- A failing `docker compose` → the CLI stops at that showcase, prints which one, exits non-zero, does not seed. (Task 5 `test_compose_failure_stops_before_seed`.)
- Host Ollama running and `OLLAMA_URL` unset → prosa gets `http://host.docker.internal:11434`; `OLLAMA_URL` set by the user is never overridden. (Task 4 `test_host_ollama_*`.)

---

### Task 1: Repo, stacks model and dependency order

**Files:**
- Create: `demo` (executable, `#!/usr/bin/env python3`, adds repo dir to `sys.path`, calls `vitrine.cli.main()`), `vitrine/__init__.py`, `vitrine/stacks.py`, `tests/test_stacks.py`, `.gitignore` (+ `.vitrine/`, `__pycache__/`), `pyproject.toml` (ruff config only, `requires-python = ">=3.11"`).

**Interfaces:**
- Produces: `@dataclass(frozen=True) Stack(key: str, repo: str, title: str, needs: tuple[str, ...], urls: tuple[tuple[str, str], ...], health: tuple[str, ...])`; `STACKS: dict[str, Stack]` with keys `pay` (repo `vintem`), `market` (`balaio`, needs `pay`), `assist` (`prosa`, needs `pay`, `market`); `resolve(names: list[str]) -> list[Stack]` (`all` = every stack; dependencies first, no duplicates, unknown name → `ValueError("unknown showcase 'x'; choose pay, market, assist or all")`).
- URLs (label, url): pay: Dashboard `http://localhost:8412`, Payments API `http://localhost:8411`, Ledger API `http://localhost:8410`, Wallet API `http://localhost:8413`, Grafana `http://127.0.0.1:3410`; market: Storefront `http://localhost:8423`, Seller dashboard `http://localhost:8423/seller`, Catalog API `:8420`, Orders API `:8421`, Shipping API `:8422`; assist: Operator console `http://127.0.0.1:8611/console/`, Agent API `:8611`, Knowledge API `:8610`.
- Health URLs: pay `http://localhost:8411/actuator/health`, `http://localhost:8410/actuator/health`; market `http://localhost:8421/actuator/health`, `http://localhost:8422/actuator/health`, `http://localhost:8420/actuator/health`; assist `http://127.0.0.1:8611/health`, `http://127.0.0.1:8610/health`.

- [ ] Step 1: tests `test_resolve_market_pulls_pay_first` (`[s.key for s in resolve(["market"])] == ["pay","market"]`), `test_resolve_all_orders_by_dependency` (`== ["pay","market","assist"]`), `test_resolve_dedupes` (`resolve(["assist","pay"])` → three, pay first), `test_resolve_unknown_raises`.
- [ ] Step 2: `python3 -m unittest discover -s tests` → FAIL (import error).
- [ ] Step 3: implement `vitrine/stacks.py` (depth-first over `needs`).
- [ ] Step 4: tests pass. Commit `feat: showcase model and dependency order`.

### Task 2: Compose runner and checkouts

**Files:** Create `vitrine/compose.py`, `vitrine/checkouts.py`, `tests/test_compose.py`, `tests/test_checkouts.py`.

**Interfaces:**
- Produces: `Runner = Callable[[list[str], dict[str, str] | None], int]` (argv, extra env → exit code); `default_runner` uses `subprocess.run(argv, env=os.environ | extra)`. `Compose(runner: Runner)` with `up(checkout: Path, env: dict[str,str], services: list[str] | None = None) -> None` → argv `["docker","compose","--project-directory",str(checkout),"-f",str(checkout/"compose.yaml"),"up","-d","--build","--wait", *services]`; `down(checkout: Path, volumes: bool) -> None` (`down` plus `-v` when asked). Non-zero exit → `ComposeError(f"docker compose {verb} failed in {checkout.name} (exit {code})")`.
- `find_checkouts(root: Path, stacks: list[Stack]) -> dict[str, Path]` (key → `root/repo`); a missing dir or one without `compose.yaml` → `MissingCheckout(repo, root)` whose message is `"<repo> not found in <root>. Run ./demo clone, or set VITRINE_CHECKOUTS to the folder that holds it."`. `default_root() -> Path` = `$VITRINE_CHECKOUTS` or the parent of the vitrine checkout. `clone_missing(root, stacks, runner)` runs `git clone https://github.com/heitorschleder/<repo>.git <root>/<repo>` for each missing one.

- [ ] Step 1: tests with a recording fake runner: `test_up_argv`, `test_up_with_services_appends_names`, `test_down_with_volumes`, `test_nonzero_exit_raises_compose_error`, `test_missing_checkout_is_reported` (tmp dir without `balaio/compose.yaml` → `MissingCheckout` mentioning `balaio` and `./demo clone`), `test_clone_only_missing`.
- [ ] Step 2: run → FAIL. Step 3: implement. Step 4: pass. Commit `feat: compose runner and checkout discovery`.

### Task 3: JSON client, state and webhook wiring

**Files:** Create `vitrine/http.py`, `vitrine/state.py`, `vitrine/wiring.py`, `tests/fake_vintem.py` (in-thread `http.server` implementing `GET/POST /webhook-endpoints`, `DELETE /webhook-endpoints/{id}` with the bearer key check), `tests/test_wiring.py`, `tests/test_state.py`.

**Interfaces:**
- `http.call(method: str, url: str, *, headers: dict[str,str] | None = None, body: object | None = None, timeout: float = 10) -> tuple[int, Any]` (JSON in/out, empty body → `None`; HTTP error statuses are returned, connection errors raise `Unreachable(url)`). `wait_healthy(urls: list[str], timeout_s: float, sleep=time.sleep) -> list[str]` returns the URLs still down.
- `State(path: Path)` with `.data: dict`, `load()`, `save()` (writes atomically, mode 0600, creates the parent dir). Keys: `webhook: {"id": str, "secret": str}`, `seeded: list[str]` (stack keys).
- `WEBHOOK_URL = "http://host.docker.internal:8421/webhooks/vintem"`; `SAMPLE_KEY = "vk_test_SamplePadariaCentralSandbox00001"`; `ensure_webhook(payments_url: str, state: State) -> str` returns the `whsec_` secret: if state's id is in `GET /webhook-endpoints` → reuse; else delete every listed endpoint whose `url == WEBHOOK_URL`, `POST {"url": WEBHOOK_URL}`, store id + secret, save. Non-2xx → `WiringError` with the status and body.

- [ ] Step 1: tests against the fake: `test_creates_endpoint_and_stores_secret`, `test_reuses_endpoint_from_state` (second call: no POST, same secret), `test_recreates_when_state_endpoint_missing` (fake cleared + one stale endpoint with our URL → stale deleted, one endpoint left, new secret), `test_state_round_trip_and_mode_0600`, `test_wait_healthy_reports_down_urls`.
- [ ] Step 2: FAIL. Step 3: implement. Step 4: pass. Commit `feat: webhook wiring with persisted state`.

### Task 4: Environment per showcase

**Files:** Create `vitrine/environment.py`, `tests/test_environment.py`.

**Interfaces:**
- `stack_env(key: str, state: State, environ: Mapping[str,str], host_ollama_up: Callable[[], bool]) -> dict[str,str]`: `market` → `{"VINTEM_WEBHOOK_SECRET": state.data["webhook"]["secret"]}`; `assist` → `{"OLLAMA_URL": "http://host.docker.internal:11434"}` only when `OLLAMA_URL` is not in `environ` and `host_ollama_up()`; else `{}`. `host_ollama_up()` = `GET http://localhost:11434/api/tags` answers 200 within 2 s.

- [ ] Step 1: tests `test_market_gets_secret`, `test_host_ollama_used_when_up`, `test_host_ollama_not_used_when_down`, `test_host_ollama_never_overrides_user_value`.
- [ ] Step 2–4 as usual. Commit `feat: per-showcase environment`.

### Task 5: Seed scenario and CLI

**Files:** Create `vitrine/seed.py`, `vitrine/cli.py`, `tests/test_cli.py`, `tests/test_seed.py` (route-table fake `call`: claim loop, Pix txid lookup, poll timeout).

> As built: `up` builds only with `--build` (compose's `--build` recreates every built container), Prosa's `ingest` runs after `--wait` with `--exit-code-from`, the seeders take `state` first, and the claim loop tries only shipments shaped like ours, newest first. Checkout and state tests live in `tests/test_compose.py` and `tests/test_wiring.py`.

**Interfaces:**
- `seed_pay(call=http.call, run_id: str) -> list[str]` (lines to print): with `SAMPLE_KEY`, card R$ 120,00 `4111111111111111` "Sample order 2001 (sample)" → capture → refund R$ 20,00; Pix R$ 45,90 "Sample order 2002 (sample)" → `POST /sandbox/pix/{txid}/pay`; card R$ 89,90 with `4000000000070005` (declined). Idempotency keys `vitrine-{run_id}-<step>`.
- `seed_market(call, run_id, sleep) -> list[str]`: cart with 2 × `00000000-0000-4000-b200-000000000002`, checkout as "Ana Lima (sample)" / `ana@example.com`, Curitiba address from balaio's README, pay by card `4111111111111111` → `CONFIRMED`; second order of 1 unit paid by Pix, sandbox pay on Vintém, poll `GET /orders/{id}` up to 15 s for `CONFIRMED`; with courier key `ck_test_SampleCourierJoaoSandbox00000001` claim the first order's shipment (poll shipments up to 10 s), pick up, post one position (-25.4284, -49.2733). Returns lines naming order ids and tracking code.
- `main(argv: list[str] | None = None, *, compose=None, runner=None, call=None, root=None, state_path=None) -> int` commands: `up [pay|market|assist|all]...` (default `all`), `down [--volumes] [names]` (reverse order), `status`, `seed [names]` (forces a new seed), `clone`. `up` flow per resolved stack: `market` → `ensure_webhook` before its compose up; `compose.up(checkout, stack_env(...))`; after all are up, `wait_healthy`, then seed each stack in `pay`/`market` not in `state.seeded`, append, save; finally print the URL table and, when assist is up, a sample operator question naming the seeded order. Exit codes: 0 ok, 1 compose/wiring/seed failure (message names the showcase), 2 usage or missing checkout.

- [ ] Step 1: tests with fake runner, fake `call` and tmp state: `test_up_market_runs_pay_then_market_with_secret`, `test_up_twice_seeds_once`, `test_compose_failure_stops_before_seed` (runner returns 1 for balaio → exit 1, no seed calls, message names `balaio`), `test_down_runs_in_reverse_with_volumes`, `test_unknown_showcase_exit_2`.
- [ ] Step 2–4. Commit `feat: demo CLI with seed scenario`.

### Task 6: Live run, docs, CI

**Files:** `README.md`, `docs/adr/0001-separate-compose-projects.md`, `.github/workflows/ci.yml` (Python 3.11 + 3.13: `ruff check`, `ruff format --check`, `python -m unittest discover -s tests`), `docs/plans/2026-11-30-x1-demo-compose.md` (copy of this plan).

- [ ] Step 1: live: `./demo up all` from a clean state on this machine; record timings; `./demo up all` again (no new endpoint, "already seeded"); `./demo status`; open Vintém dashboard and Balaio seller dashboard with Playwright at 390 and 1440 px to confirm the seeded data shows; `./demo down`.
- [ ] Step 2: README: what it starts, requirements (Docker, ~10 GB RAM for all three, Python 3.11+, the three checkouts), commands, URL table, sample keys, what the seed creates, how to reset, troubleshooting (ports, Ollama on CPU). ADR 0001 records the merged-compose rejection and host.docker.internal wiring.
- [ ] Step 3: commit `docs: README, ADR 0001 and CI`.
