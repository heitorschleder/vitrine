import { defineConfig } from "@playwright/test";

import { walletBuild } from "./src/stacks.js";

/**
 * Records the journey for the README: `npm run record` writes docs/images/journey.mp4 and journey.gif.
 * Needs the showcases running (`./demo up`), the wallet app's web build in the vintem checkout, and
 * ffmpeg. Not part of `npm test`.
 */
export const WALLET_APP_PORT = Number(process.env.WALLET_APP_PORT ?? 5570);

export default defineConfig({
  testDir: "journey",
  testMatch: "*.record.ts",
  workers: 1,
  reporter: [["list"]],
  // Two or three model turns of 10-50 s each, plus the webhooks and the courier.
  timeout: 600_000,
  expect: { timeout: 20_000 },
  use: {
    browserName: "chromium",
    launchOptions: { slowMo: 120 },
    // A stalled click fails the run quickly instead of waiting out the whole timeout.
    actionTimeout: 30_000,
  },
  webServer: {
    command: `python3 -m http.server ${WALLET_APP_PORT} --bind 127.0.0.1 --directory "${walletBuild()}"`,
    url: `http://127.0.0.1:${WALLET_APP_PORT}`,
    reuseExistingServer: true,
  },
});
