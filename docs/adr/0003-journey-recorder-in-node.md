# 0003 — The journey recording is a Node package beside the standard-library CLI

- Status: accepted
- Date: 2026-12-09

## Context and problem

The README needs one recording of the whole journey through the apps: Balaio's storefront, the Vintém
wallet app (a Flutter web build), Balaio's order page and Prosa's operator console. The showcases record
their own demos with Playwright's Node test runner. `./demo` is Python with the standard library only, so
it runs with nothing to install.

## Considered options

1. **Python Playwright inside the CLI** (`./demo record`). The CLI would need a third-party package and
   a browser download for every user, for a command almost nobody runs.
2. **A small Node package in `recording/`**, using Playwright's test runner as the showcases do.
3. **Screen capture by hand.** Not repeatable, and nothing checks that what was filmed is the journey.

## Decision

Option 2. `recording/` has its own `package.json` and lock file, and `./demo` does not call it.
Each scene records its own browser window, so the wallet keeps its phone size. ffmpeg joins the scenes,
cuts the waits for the model and makes the GIF. The script checks every screen it films, so a broken
journey fails the recording instead of producing a misleading GIF.

## Consequences

- `./demo` keeps zero dependencies. Recording needs Node, ffmpeg and the wallet's web build, as the
  README says.
- CI runs the recorder's unit tests and type check. The recording itself needs the four stacks and a
  model, so it is checked by running it, like the seed scenario.
- The model's waits are cut from the video. The README says so, so nobody reads the copilot as faster
  than it is.
