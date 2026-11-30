# 0001 — Run each showcase's own compose project instead of one merged file

- Status: accepted
- Date: 2026-11-30

## Context and problem

The backlog asks for one command that brings up Vintém, Balaio and Prosa together. Each already has a
`compose.yaml` that works alone and reaches the others through ports on the host
(`host.docker.internal:8411`, `:8421`, `:8422`). Running them together still took manual steps: start
them in order, register Balaio as a webhook endpoint on Vintém, restart Balaio's orders service with the
secret, and create some activity so the dashboards are not empty.

## Considered options

1. **One compose file with `include:`** pointing at the three repositories. Compose merges included
   files into one project and fails on duplicate service names; Vintém and Balaio both define
   `postgres` and `kafka`. Renaming them would change both repositories for the demo's sake, and the
   webhook secret, which exists only after Vintém is running, still needs a step outside compose.
2. **A copy of every service in one new compose file**, wired by container name. It drifts from the
   showcases' own files the first time one of them changes.
3. **A small script that runs the three compose projects in order** and does the steps between them.

## Decision

Option 3: `./demo`, Python 3 standard library only. It runs `docker compose --project-directory
<checkout> up -d --wait` per showcase, dependencies first, so each keeps its own project name, volumes and
defaults. Between Vintém and Balaio it registers the webhook endpoint and passes the secret through
`VINTEM_WEBHOOK_SECRET`. A state file (`.vitrine/state.json`) remembers the endpoint id, the secret and
which showcases were seeded, so a second run changes nothing.

Two compose behaviours shaped the details:

- `up --build` recreates every built container even when the image did not change, so `./demo up`
  builds only missing images and `./demo up --build` is opt-in.
- `up --wait` fails when a container exits, even with code 0, unless another service depends on it.
  Prosa's `ingest` is such a job, so the script starts the other services with `--wait` and then runs
  `ingest` with `--exit-code-from`.

## Consequences

- The showcases stay the source of truth: the demo uses their compose files unchanged, and each still
  runs alone with `docker compose up`.
- Traffic between showcases goes through the host's ports, not a shared Docker network, so the demo
  expects the default ports. Moving one means changing the URLs the others use.
- The demo needs Python 3.11 next to Docker. The script uses no third-party packages.
