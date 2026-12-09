# X6 — Recorded journey (GIF + MP4) for vitrine's README

> **For agentic workers:** execute with superpowers:executing-plans (nightly mode, inline). TDD for the
> pure parts (video filter building, cut ranges); the recording itself is checked by running it.

**Goal:** one recording of the whole product, scripted with Playwright against the running stacks:
storefront order with Pix → the wallet app pays the code → the order page confirms and follows the
package live → the operator console refunds through the copilot → the order page and the wallet show the
refund. Output `docs/images/journey.gif` (README) and `docs/images/journey.mp4` (full quality), next to
the E6 `./demo journey` output already in the README (refreshed with this session's run).

**Architecture:** `vitrine/recording/` is a small Node + TypeScript package (Playwright test runner, as
X2 did in each showcase). Each scene records its own page (web apps at 1280×720, the wallet's Flutter web
build at 390×720), opens with a short title card (`page.setContent`), and notes the time ranges spent
waiting for the 7B model. `src/video.ts` turns the scenes into one video with ffmpeg: constant 25 fps,
the model waits cut to about a second, the wallet padded to 1280×720, concat, then H.264 MP4 and a
two-pass palette GIF. The vitrine Python CLI stays standard-library only; the recorder is opt-in.

**Tech:** Node 22, `@playwright/test`, TypeScript strict, ffmpeg (libx264). The wallet build comes from
the vintem checkout (`apps/mobile/build/web`, built with `--dart-define=WALLET_URL=http://localhost:8413`),
served by `python3 -m http.server` like vintem's e2e config.

## Tasks

1. **Scaffold** `recording/` (package.json with `test`, `typecheck`, `record`; tsconfig strict;
   `playwright.config.ts` for unit tests in `tests/`, `playwright.record.config.ts` for `journey/`;
   `.gitignore` for node_modules, test-results).
2. **TDD `src/video.ts`:** `mergeCuts(cuts, keepS)` (shrinks each wait to `keepS`, drops empty or
   overlapping ranges, sorts), `sceneFilter({ width, height, cuts })` (fps=25, `select` that drops the cut
   ranges + `setpts`, pad to 1280×720 centred), `gifFilters(width, fps)`. Tests first, watch them fail.
3. **`src/stacks.ts`:** URLs, sample keys (sandbox values from the READMEs), `fetch` helpers: health of
   every service with a clear "start it with ./demo up" message; restock the sample coffee; clear stale
   handoffs (opt-in `RECORD_CLEAR_QUEUE=1`, like prosa's demo); start the buyer's widget handoff;
   claim / pick up / GPS as the sample courier (newest matching package, as `seed._claim_shipment`);
   wallet build check (exists and points at the wallet URL).
4. **`src/scenes.ts`:** `Scene` = a page in its own context with video, a `t0`, `wait(fn)` that records a
   cut range around slow waits, and `finish()` that saves the webm.
5. **`journey/journey.record.ts`:** the five scenes with assertions on what the code guarantees (status
   texts, balances, the pending refund action), never on the model's wording; copilot asked like the E6
   journey (track, then refund naming payment and amount, one fallback ask). `finally` closes the handoff.
6. **Record**, inspect frames (390/1280 stills from the MP4), keep GIF ≤ 10 MB (lower width/fps if not).
7. **README:** GIF at the top of "The journey", link to the MP4, "Recording the journey" section
   (prerequisites, commands, what it writes to the sandbox, the cut model waits), fresh journey output.
   CI job: `npm ci`, typecheck, unit tests. ADR 0003 (Node recorder beside the stdlib CLI).
8. Full suites (Python unittest + ruff, recorder unit tests + typecheck), §10 self-review on the GIF frames,
   code review, PR with this plan in `docs/plans/`.
