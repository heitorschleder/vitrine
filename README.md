# Vitrine

One command starts the showcases together: Vintém (payments), Talão (invoices), Balaio (marketplace)
and Prosa (support assistant). It wires them to each other and creates a round of sample activity, so
every dashboard has something to show.

```bash
./demo up
```

```
Starting Vintém (payments) from ~/projects/portfolio/vintem
Starting Talão (invoices) from ~/projects/portfolio/talao
Starting Balaio (marketplace) from ~/projects/portfolio/balaio
Starting Prosa (support assistant) from ~/projects/portfolio/prosa
Using the Ollama running on this machine (set OLLAMA_URL to choose another)
Vintém: card R$ 120,00 captured, R$ 20,00 refunded (6c1abdd7-…)
Vintém: Pix R$ 45,90 paid (d6b64b78-…)
Vintém: card R$ 89,90 declined (22107149-…)
Balaio: order 2e2cc62a-… paid by card, package BLG4SKAFC3DU on its way
Balaio: order c792fbba-… paid by Pix, confirmed 1.3 s after payment
Talão: NF-e 1 authorized for Casa Aroma (sample) (4126…)
Order page: http://localhost:8423/orders/2e2cc62a-…

Vintém (payments)
  Merchant dashboard   http://localhost:8412
  …
Ask Prosa in the operator console: "Where is order 2e2cc62a-…?"
```

## What it starts

```
  Balaio      ── card and Pix payments ──▶  Vintém
  :8420-8423  ◀──── signed webhooks ──────  :8410-8413
   │  ▲                                         ▲
   │  │ track orders                            │ payment status, refunds
   │  └──────────────── Prosa ──────────────────┘
   │                   :8610-8611
   │ one invoice per seller of a confirmed order
   ▼
  Talão
  :8430
```

Each showcase runs from its own repository and its own `compose.yaml`, as its own compose project
(`vintem`, `talao`, `balaio`, `prosa`). They reach each other through ports published on the host
(`host.docker.internal` from inside a container), which are the defaults the showcases already use
when run alone. [ADR 0001](docs/adr/0001-separate-compose-projects.md) explains why this is not one
merged compose file.

`./demo up` does, in order:

1. `docker compose up -d --wait` in `vintem`. Compose builds an image only when it is missing.
2. `docker compose up -d --wait` in `talao`, whose API answers on `127.0.0.1:8430`. Talão's `main` still
   defaults to port 8420, which collides with Balaio's catalog, until talao PR #2 moves it to 8430.
3. Registers Balaio's orders service as a webhook endpoint on Vintém's sample merchant, and keeps the
   signing secret Vintém shows once in `.vitrine/state.json` (git-ignored, mode 0600).
4. `docker compose up -d --wait` in `balaio` with `VINTEM_WEBHOOK_SECRET` set to that secret, so a Pix
   payment confirms the order within about a second instead of waiting for the 5-second reconciler.
   When Prosa starts in the same run, Balaio also gets `PROSA_WIDGET_URL`
   (`http://127.0.0.1:8611/widget/widget.js`), so the storefront shows Prosa's "Help" chat. When Talão
   starts in the same run, Balaio gets `TALAO_URL` (`http://host.docker.internal:8430`), so each seller
   of a confirmed order issues an invoice through Talão. A value you set yourself wins; `./demo up
   market` alone leaves the storefront without the chat and the orders without invoices.
5. `docker compose up -d --wait` in `prosa`, then its `ingest` job to completion. If an Ollama answers on
   `localhost:11434` and you did not set `OLLAMA_URL`, Prosa uses it (Metal GPU on a Mac) instead of the
   Ollama in Docker, which runs on the CPU.
6. Checks every service from the host, then creates the sample activity once (below).

Run it again and it changes nothing: same webhook endpoint, same secret, no container recreated, no
new sample activity (about 8 seconds). If Vintém lost its data, the next run notices that its endpoint
is gone, deletes any old endpoint with the same URL (Vintém never shows their secrets again), and
registers a new one. Compose then restarts Balaio's orders service with the new secret.

## Requirements

- Docker with Compose 2.20 or newer, and 8 GB of memory for Docker (Docker Desktop's default on a
  16 GB Mac). Measured on 2026-12-08 with all four showcases up, Prosa on the host's Ollama, one copilot
  answer, a seed round and a 30-second load test on Vintém's payments: **4.6 GB** at peak, adding up
  each container's highest `docker stats` reading. With `./demo up --lite` it was **4.0 GB**. Every
  container has a memory limit and each Java service sizes its heap from it
  ([ADR 0002](docs/adr/0002-memory-budget.md)), so one busy service cannot take the others down.
  These figures assume Ollama runs on the host. Without it, Prosa's Ollama runs in Docker and needs
  about 5 GB more for the 7B model: give Docker 12 GB, or leave `assist` out (`./demo up market fiscal`).
- Python 3.11 or newer (the script uses the standard library only).
- The four repositories cloned next to this one. `./demo clone` clones the missing ones, or point
  `VITRINE_CHECKOUTS` at the folder that holds them.
- For Prosa: Ollama on the host with `qwen2.5:7b` and `nomic-embed-text`, or patience and the extra
  memory above. Prosa's compose
  pulls both models (about 5 GB) the first time, into the host's Ollama when it is the one in use, into
  Docker otherwise.

The first `./demo up` builds every image and takes several minutes. Later runs take seconds.

## Commands

| Command | What it does |
|---|---|
| `./demo up [pay\|fiscal\|market\|assist\|all]` | Starts the showcases and what they need (`market` also starts `pay`; `assist` starts `pay`, `market` and `assist`; only `all` or `fiscal` start Talão), wires and seeds them. Default `all` |
| `./demo up --build` | The same, rebuilding the images first. Use it after pulling new code in a showcase |
| `./demo up --lite` | The same without Vintém's Grafana, Tempo and Prometheus (about 0.4 GB less); stops them if a previous run started them. Payments keeps working and its traces are dropped |
| `./demo status` | Which showcases answer, and their addresses |
| `./demo seed [pay\|market]` | Another round of sample activity |
| `./demo down [names]` | Stops them, last started first; data stays |
| `./demo down --volumes [names]` | Also deletes their data, and forgets what the state file said about it |
| `./demo journey` | Runs the whole buyer journey against the running showcases and checks every step (below) |
| `./demo clone` | Clones the showcase repositories that are missing |

Each showcase still runs on its own with `docker compose up` in its repository. Everything here goes
through those same compose files.

## Sample activity

All of it goes through the public APIs, with sandbox cards and the sample merchant, seller and courier
the showcases already ship. Descriptions and the buyer are labelled "(sample)"; the buyer's CPF,
`529.982.247-25`, is a made-up number with valid check digits.

| Where | What |
|---|---|
| Vintém | 30 to 90 days of generated payments for the sample merchant, so the Reports charts are full. Vintém writes them on first start (labelled "Sample data", random per run); the seed prints the window and the seed that reproduces it (`VINTEM_SAMPLE_HISTORY_SEED`) |
| Vintém | Card R$ 120,00 authorized, captured and R$ 20,00 refunded; Pix R$ 45,90 paid through the sandbox bank; card R$ 89,90 declined (`4000000000070005`) |
| Balaio | Order of two packs of coffee paid by card; its package claimed and picked up by the sample courier, with one GPS point in Curitiba |
| Balaio | Order of one pack paid by Pix, confirmed by Vintém's webhook |
| Talão | The card order's invoice, one per seller, issued by Balaio when the order confirms. The seed waits up to 20 s for it and prints its number and access key |
| Prosa | Nothing stored; the last line suggests a question about the order above |

| Sign in | Key, token or user |
|---|---|
| Vintém merchant dashboard (`:8412`) | `owner@padaria.example` / `sandbox-owner-1` (owner), `viewer@padaria.example` / `sandbox-viewer-1` (viewer) |
| Vintém payments API (`:8411`) | `vk_test_SamplePadariaCentralSandbox00001` |
| Balaio seller dashboard (`:8423/seller`) | `bk_test_SampleCasaAromaSandbox0000000001` |
| Balaio courier app | `ck_test_SampleCourierJoaoSandbox00000001` |
| Prosa operator console (`:8611/console/`) | `sandbox-operator-token` |
| Talão API (`127.0.0.1:8430`) | None: it is bound to this machine only |

These are sandbox values for a local stack, documented in each showcase's README.

## The journey

![The journey: a Balaio order paid with Pix from the Vintém wallet app, tracked live, refunded through Prosa's copilot](docs/images/journey.gif)

The same journey in the apps, recorded against the running showcases (70 s; full quality in
[docs/images/journey.mp4](docs/images/journey.mp4)): a buyer orders coffee from Casa Aroma (sample) and
chooses Pix, Ana pays the code in the Vintém wallet app, the order page shows it confirmed with Talão's
invoice authorized, and the package moves live on the order page, then an operator has Prosa's copilot propose the
refund and confirms it, Balaio shows the order refunded and Ana's wallet gets the money back. The waits
for the model's answers are cut to under two seconds each; everything else plays at real speed.
[Recording the journey](#recording-the-journey) says how to record it again.

`./demo journey` runs the whole product end to end against the stacks `./demo up` started, and prints
one line per step. Exit code 0 means every step passed.

1. Balaio has the sample coffee in stock. When repeated runs sold it out, it adds 10 packs through
   Balaio's admin stock API, and the line says so.
2. A buyer orders one pack on Balaio and chooses Pix.
3. Ana Lima (sample) signs in to her Vintém wallet.
4. The wallet reads Balaio's Pix code as a charge from the merchant, for the order's amount.
5. Ana pays it from the wallet, and her balance drops by that amount.
6. Balaio confirms the order (Vintém's webhook).
7. Talão authorizes the seller's invoice.
8. The sample courier claims the package, picks it up and sends a GPS point.
9. Tracking shows the package picked up, with its live position.
10. In Prosa, the operator asks the copilot where the order is; it must look it up with `track_order`.
11. The operator asks for a full refund; the copilot must propose one for that payment and amount. A
    7B model sometimes does not, so the journey asks once more, naming the payment id and the amount in
    centavos. If there is still no proposal, the step fails and shows the model's reply.
12. The operator confirms the refund.
13. Vintém shows the payment `REFUNDED`.
14. Ana's balance is back where it started.
15. Balaio shows the order `REFUNDED`, for the full amount.
16. Talão shows the invoice `CANCELLED`.
17. Shipping cancelled the package, or flagged it to go back to the seller when it was already picked up
    (as here).

After the first failure the other steps print `SKIP`, since each needs the one before. Ana's wallet
session is signed out at the end either way. Each run creates a new order and a new payment (the
idempotency keys carry the run's timestamp), so it can run as often as you like.

A real run on 2026-12-09, against the stacks of `./demo up --build --lite`, Prosa on the host's Ollama
(`qwen2.5:7b`), 23 seconds in total:

```
Journey 20261209004821 against the running showcases
PASS   1. Balaio has coffee in stock: 13 packs of coffee available
PASS   2. A buyer orders on Balaio and gets a Pix code: order fa8f738e-…, R$ 24,90, Pix code issued
PASS   3. Ana signs in to her Vintém wallet: balance R$ 1.500,00
PASS   4. The wallet reads the code as a merchant charge: charge from Padaria Central (sample), R$ 24,90
PASS   5. Ana pays it from the wallet: Vintém payment 71bc07a3-…; Ana's balance R$ 1.475,10
PASS   6. Balaio confirms the order: CONFIRMED 1.3 s after payment
PASS   7. Talão authorizes the invoice: NF-e 8 AUTHORIZED for Casa Aroma (sample)
PASS   8. The courier claims, picks up and sends GPS: package BL3UTZRY6WMN claimed, picked up, one GPS point in Curitiba
PASS   9. Tracking shows the package on its way: PICKED_UP, live position shown, on its way to Curitiba
PASS  10. Prosa's copilot says where the order is: "Your order fa8f738e-… is confirmed and the total amount was R$ 24,90. The item you ordered was "Café moído para coado 250 g" from "Ca…"
PASS  11. The copilot proposes a full refund: refund of R$ 24,90 proposed, waiting for the operator
PASS  12. The operator confirms the refund: EXECUTED
PASS  13. Vintém shows the payment REFUNDED: REFUNDED
PASS  14. Ana's balance is restored: back to R$ 1.500,00
PASS  15. Balaio marks the order REFUNDED: REFUNDED, R$ 24,90
PASS  16. Talão cancels the invoice: NF-e 8 CANCELLED
PASS  17. Shipping cancels or flags the package: BL3UTZRY6WMN flagged: return to seller
Journey passed: 17 of 17 steps
```

Ids are shortened here. A second run right after passed all 17 steps too, and no container restarted or
was killed for memory.

## Recording the journey

`recording/` holds the Playwright script that made the GIF above. It drives the real apps against the
running showcases and checks what each screen must show (order status, invoice, package position, the
pending refund, Ana's balance back where it started), so a recording that does not follow the journey
fails instead of being saved.

Needs Node 20 or newer, ffmpeg with libx264, and the wallet app's web build in the vintem checkout:

```bash
./demo up --lite
(cd ../vintem/apps/mobile && fvm flutter build web --pwa-strategy=none --dart-define=WALLET_URL=http://localhost:8413)
cd recording
npm ci
npx playwright install chromium
npm run record    # about 2 minutes; writes docs/images/journey.mp4 and journey.gif
```

It films six scenes, each in its own browser window: the web apps at 1280×720, the wallet app at
390×720 (centred on the frame). Each scene opens with a short title card. ffmpeg cuts the copilot's
waits, joins the scenes into the MP4 and makes the GIF from it (960 px, 8 fps; the run fails if the GIF
reaches 10 MB, and the files in `docs/images/` are then left as they were).

What it changes in the sandbox, like `./demo journey`: one new order, paid from Ana's wallet and then
refunded in full, so her balance ends where it began; the coffee is restocked when sold out; the sample
courier claims the package (and briefly claims and releases older packages of the same shape that
nobody took). It stops when Prosa has open handoffs, because they would show in the console's queue;
`RECORD_CLEAR_QUEUE=1` closes them first.

## Troubleshooting

- **A port is taken.** Each showcase's README lists the variables that move its ports (for example
  `PAYMENTS_PORT`). The demo checks the defaults, so change them only when running a showcase alone.
- **`docker compose up failed in prosa`.** Run `docker compose logs` in the `prosa` checkout. On the first
  run it is usually the model download.
- **A dashboard is empty after a reset.** If you deleted a showcase's data outside `./demo` (for example
  `docker compose down -v` in its checkout), run `./demo seed pay` or `./demo seed market`. When Vintém's
  data is gone, the next `./demo up` notices on its own and seeds Vintém again.
- **`.vitrine/state.json` is broken.** Delete it. The next `./demo up` registers a new webhook endpoint
  and creates the sample activity again.
- **The seed says the invoice is still being issued.** Balaio issues it from Kafka after the order
  confirms, and retries while Talão is unreachable. The order page shows it once it is there; if it never
  comes, run `docker compose logs orders` in the `balaio` checkout.
- **A container exited with code 137, or Postgres keeps restarting.** Docker ran out of memory. Check
  Docker Desktop's memory setting (8 GB or more), stop other containers, or use `./demo up --lite`.
- **`./demo journey` fails at step 7.** "127.0.0.1:8430 … is unreachable" means Talão is not running.
  "timed out waiting for the order's invoice" means Balaio was started without Talão (for example
  `./demo up market`). `./demo up` starts both and wires them.
- **`./demo journey` fails at step 10 or 11.** The copilot needs Prosa and its chat model. A first turn
  on a cold model can take a minute; the journey waits up to 3 minutes per turn. Run it again: each run
  is independent.
- **Prosa answers slowly.** Ollama in Docker on a Mac runs on the CPU. Start Ollama on the host, then
  `./demo up assist`.

## Tests

```bash
python3 -m unittest discover -s tests -t .
uvx ruff check . && uvx ruff format --check .
```

The unit tests run the CLI against a fake `docker compose` and an in-process stand-in for Vintém's
webhook-endpoint API. The journey's tests run its 17 steps against a fake of the four showcases'
APIs, including the failures: a stack down, a wallet that cannot read the code, a copilot that does not
propose the refund, a refund that does not reach the wallet. The seed scenario talks to the real services, so it is checked by running
`./demo up` (results above, 2026-11-30, cached images: 79 s for the first run, 8 s for the next). The
Talão step and its seed line came later and have not been through a full run yet.

The recorder's own logic (cutting the waits, the ffmpeg filters) has unit tests:

```bash
cd recording && npm ci && npm test && npm run typecheck
```

## Decisions

See [`docs/adr/`](docs/adr/).

---

Built with AI under the direction and review of Heitor Schleder.
