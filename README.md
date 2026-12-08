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
| `./demo clone` | Clones the showcase repositories that are missing |

Each showcase still runs on its own with `docker compose up` in its repository. Everything here goes
through those same compose files.

## Sample activity

All of it goes through the public APIs, with sandbox cards and the sample merchant, seller and courier
the showcases already ship. Descriptions and the buyer are labelled "(sample)"; the buyer's CPF,
`529.982.247-25`, is a made-up number with valid check digits.

| Where | What |
|---|---|
| Vintém | Card R$ 120,00 authorized, captured and R$ 20,00 refunded; Pix R$ 45,90 paid through the sandbox bank; card R$ 89,90 declined (`4000000000070005`) |
| Balaio | Order of two packs of coffee paid by card; its package claimed and picked up by the sample courier, with one GPS point in Curitiba |
| Balaio | Order of one pack paid by Pix, confirmed by Vintém's webhook |
| Talão | The card order's invoice, one per seller, issued by Balaio when the order confirms. The seed waits up to 20 s for it and prints its number and access key |
| Prosa | Nothing stored; the last line suggests a question about the order above |

| Sign in | Key or token |
|---|---|
| Vintém merchant dashboard (`:8412`) | `vk_test_SamplePadariaCentralSandbox00001` |
| Balaio seller dashboard (`:8423/seller`) | `bk_test_SampleCasaAromaSandbox0000000001` |
| Balaio courier app | `ck_test_SampleCourierJoaoSandbox00000001` |
| Prosa operator console (`:8611/console/`) | `sandbox-operator-token` |
| Talão API (`127.0.0.1:8430`) | None: it is bound to this machine only |

These are sandbox values for a local stack, documented in each showcase's README.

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
- **Prosa answers slowly.** Ollama in Docker on a Mac runs on the CPU. Start Ollama on the host, then
  `./demo up assist`.

## Tests

```bash
python3 -m unittest discover -s tests -t .
uvx ruff check . && uvx ruff format --check .
```

The unit tests run the CLI against a fake `docker compose` and an in-process stand-in for Vintém's
webhook-endpoint API. The seed scenario talks to the real services, so it is checked by running
`./demo up` (results above, 2026-11-30, cached images: 79 s for the first run, 8 s for the next). The
Talão step and its seed line came later and have not been through a full run yet.

## Decisions

See [`docs/adr/`](docs/adr/).

---

Built with AI under the direction and review of Heitor Schleder.
