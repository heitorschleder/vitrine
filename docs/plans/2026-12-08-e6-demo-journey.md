# E6: `./demo journey` — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `./demo journey` runs the whole buy → pay → ship → track → copilot → refund journey against the running stacks, printing one PASS/FAIL line per step, exit code 0 only when every step passes.

**Architecture:** A new module `vitrine/journey.py` holds an ordered list of `Step(title, run)`; each `run(ctx, call, sleep)` reads and writes a shared `Journey` context, returns a one-line detail on success and raises `StepFailed` (or `Unreachable` / `SeedError`) on failure. `run_journey` prints `PASS`/`FAIL` per step, `SKIP` for every step after the first failure (each depends on the one before), and a summary. It reuses `seed.py`'s `_checkout`, `_poll`, `_claim_shipment` and `_expect`. `cli.py` gets a `journey` subcommand. Tests use the `Routes` fake style already in `tests/test_seed.py`, with a stateful fake of the four showcases for the end-to-end unit test.

**Tech Stack:** Python 3.11 stdlib (`unittest`, `urllib`), ruff.

**Spec:** backlog item E6 in `docs/superpowers/plans/2026-11-29-roadmap-backlog.md`.

## Global Constraints

- Branch `e6-demo-journey` from `e7-memory-limits` (E7 is `[~]`, vitrine#4); say so in the PR body.
- Public text in English. Sample data labelled "(sample)". Every commit ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Only the public/sandbox APIs and sandbox credentials the showcases already document.

## API facts (checked in each repo on 2026-12-08)

| Step | Call | Pass when |
|---|---|---|
| Stock | `GET :8421/admin/stock/{COFFEE}` (`Bearer sandbox-admin-token`); if `available < 1`, `POST …/adjustments` `{"delta": 10, "reason": "vitrine journey restock"}` + Idempotency-Key | available ≥ 1 |
| Order | `_checkout(call, 1)`, then `POST :8421/orders/{id}/payments` `{"method":"PIX"}` | 202, `payment.pix.copyPaste` |
| Wallet sign-in | `POST :8413/sessions` `{"document":"52998224725","password":"vintem-sandbox"}` → `token`; `GET /me` → `balanceMinor` | 200/201 |
| Read code | `POST :8413/pix/codes/read` `{"copyPaste"}` | `kind == CHARGE`, `charge.amountMinor == totalMinor`, `charge.status == PENDING` |
| Pay | `POST :8413/pix/charge-payments` + Idempotency-Key | `status == COMPLETED`; keep `paymentId`; `/me` balance = before − total |
| Confirmed | poll `GET :8421/orders/{id}` 15 s | `status == CONFIRMED` |
| Invoice | poll the order 30 s until no invoice PENDING | ≥1 invoice, all `AUTHORIZED`; none → fail "Balaio runs without Talão: start it with ./demo up" |
| Courier | `_claim_shipment(call, id, 1, sleep)`, `/pickup`, `/positions` | as in seed |
| Tracking | `GET :8422/tracking/{code}` | `status == PICKED_UP` and `currentPosition` present |
| Copilot | `POST :8611/conversations`, then `/messages` `{"text":"Where is order <id>?"}`, timeout 180 s | a `track_order` tool call with `isError == false`, non-empty reply |
| Refund proposed | `/messages` `"Refund the full R$ X,XX on Vintém payment <paymentId> (Balaio order <id>). The buyer cancelled."` up to 2 attempts | an action `kind == refund`-like with `status == PENDING`, `paymentId` ours, `amountMinor == total` |
| Confirm | `POST :8611/actions/{id}/confirm` | `status == EXECUTED` |
| Vintém | `GET :8411/payments/{paymentId}` (merchant key) | `status == REFUNDED` |
| Balance | `GET :8413/me` | balance == before |
| Order refunded | poll order 30 s | `status == REFUNDED`, `refundedMinor == totalMinor` |
| Invoice cancelled | poll order 30 s | every invoice `CANCELLED` |
| Shipment | poll `GET :8422/orders/{id}/shipments` 30 s | each `status == CANCELLED` or `returnToSeller` |
| (always) | `DELETE :8413/sessions/current` | best effort, never fails the run |

## Review Focus

- A stack not running → the first step that needs it fails with "… is unreachable", the rest SKIP, exit 1 (test: `Unreachable` in step 1).
- Coffee out of stock after repeated seeds and journeys → the stock step restocks once, visibly (test: available 0 → adjustment posted).
- The 7B model does not propose a refund the first time → one more, more explicit message; still nothing → FAIL naming the model's reply (test).
- A rerun of the journey must not replay an earlier run's payment: every Idempotency-Key carries the run id (test: two runs with different ids send different keys).
- Ana's session is signed out even when a step fails (test: failure in a middle step still sends `DELETE /sessions/current`).

---

### Task 1: The journey runner and its steps

**Files:**
- Create: `vitrine/journey.py`
- Test: `tests/test_journey.py`

**Interfaces:**
- Consumes: `seed._checkout(call, qty) -> dict`, `seed._poll(fetch, done, seconds, sleep, what)`, `seed._claim_shipment(call, order_id, item_count, sleep) -> dict`, `seed._expect(result, what, *statuses)`, `seed.SeedError`, `http.Unreachable`.
- Produces: `run_journey(out: Callable[[str], None], call: Call = http_call, sleep=time.sleep, run_id: str | None = None) -> int` (0 all passed, 1 otherwise); `class StepFailed(SeedError)`; `STEPS: list[Step]`.

- [ ] **Step 1: Write the failing tests** in `tests/test_journey.py`: a `FakeShowcases` class (a `call` that keeps order/payment/balance/shipment/invoice state and answers every route in the table above, Prosa included) and:
  - `test_full_journey_passes`: `run_journey` returns 0; every printed step line starts with `PASS`; last line `Journey passed: 17 of 17 steps`.
  - `test_failure_skips_the_rest`: wallet `/pix/codes/read` answers 404 → that line starts `FAIL`, every later step line starts `SKIP`, return 1, last line `Journey failed: 4 of 17 steps passed`.
  - `test_unreachable_stack_fails_the_first_step`: call raises `Unreachable` → first line `FAIL` with "is unreachable", return 1.
  - `test_restocks_when_out_of_stock`: available 0 → one `POST /admin/stock/<COFFEE>/adjustments` with delta 10.
  - `test_asks_again_when_no_refund_is_proposed` and `test_fails_when_the_copilot_never_proposes`.
  - `test_signs_out_even_after_a_failure`.
  - `test_keys_carry_the_run_id`.
- [ ] **Step 2:** `python3 -m unittest tests.test_journey` → ImportError.
- [ ] **Step 3:** Implement `vitrine/journey.py`. Amount formatting `R$ 24,90` via a small `brl(minor) -> str`. Copilot calls use `timeout=180`.
- [ ] **Step 4:** Tests pass; `uvx ruff check . && uvx ruff format --check .` clean.
- [ ] **Step 5:** Commit `E6: the journey steps and their runner`.

### Task 2: `./demo journey` and the README

**Files:**
- Modify: `vitrine/cli.py` (subcommand `journey`, injected `journey: Callable[[Callable[[str], None]], int] = run_journey`), `demo` docstring, `README.md` (Commands table row, a "Journey" section with a real run's output), `docs/how-it-works.pt-BR.md` (a paragraph).
- Test: `tests/test_cli.py`

- [ ] **Step 1:** Failing test `test_journey_command_returns_the_journey_code`: `main(["journey"], journey=lambda out: (out("x"), 1)[1])` → returns 1 and printed `x`.
- [ ] **Step 2:** Run, see it fail; implement; run the whole suite.
- [ ] **Step 3:** Real run: `./demo up --lite` (host Ollama), then `./demo journey`; paste the output in the README; fix whatever the live run reveals (each fix with a test first).
- [ ] **Step 4:** Commit `E6: ./demo journey command, README with a real run`.
