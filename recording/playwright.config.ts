import { defineConfig } from "@playwright/test";

/** Unit tests of the recorder's own logic (no browser, no stacks): `npm test`. */
export default defineConfig({
  testDir: "tests",
  testMatch: "*.spec.ts",
  reporter: [["list"]],
});
