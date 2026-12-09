import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";

import type { Browser, Page } from "@playwright/test";

import { FRAME, mergeCuts, type Range, type SceneVideo } from "./video.js";

/** Seconds of each model wait left in the video, at its start and at its end. */
const KEEP_OF_WAIT_S = 0.8;

/**
 * One scene of the recording: a page in its own browser context, so it gets its own video at its own
 * size. Slow waits for the model run through `waitCut` and are cut from the video later.
 */
export class Scene {
  private readonly waits: Range[] = [];

  private constructor(
    readonly page: Page,
    private readonly size: { width: number; height: number },
    private readonly startedAt: number,
  ) {}

  static async open(browser: Browser, size: { width: number; height: number } = FRAME): Promise<Scene> {
    const context = await browser.newContext({
      viewport: size,
      recordVideo: { dir: mkdtempSync(join(tmpdir(), "vitrine-video-")), size },
    });
    const page = await context.newPage();
    // The video starts with the page; measure from here.
    return new Scene(page, size, Date.now());
  }

  /** A plain card naming the step, shown before the scene's app opens. */
  async title(step: string, what: string): Promise<void> {
    await this.page.setContent(`<!doctype html><html lang="en"><body style="margin:0;height:100vh;display:grid;place-content:center;
      background:#f4f4f2;color:#1d1d1b;font:16px/1.5 system-ui,-apple-system,sans-serif;text-align:center;padding:0 24px">
      <p style="margin:0;color:#5c5c58;font-size:14px;letter-spacing:.04em;text-transform:uppercase">${step}</p>
      <p style="margin:4px 0 0;font-size:22px;font-weight:600">${what}</p></body></html>`);
    await this.hold(1800);
  }

  /** Holds the current screen long enough for a viewer to read it. */
  hold(ms = 1500): Promise<void> {
    return this.page.waitForTimeout(ms);
  }

  /** Runs a slow wait (a model turn) and marks it to be cut from the video. */
  async waitCut<T>(wait: () => Promise<T>): Promise<T> {
    const start = this.elapsed();
    try {
      return await wait();
    } finally {
      this.waits.push({ start, end: this.elapsed() });
    }
  }

  /** Closes the scene and saves its video. */
  async finish(): Promise<SceneVideo & { webm: string }> {
    const video = this.page.video();
    if (!video) throw new Error("No video for this page: open scenes with Scene.open()");
    await this.page.context().close();
    const webm = join(mkdtempSync(join(tmpdir(), "vitrine-scene-")), "scene.webm");
    await video.saveAs(webm);
    await video.delete();
    rmSync(dirname(await video.path()), { recursive: true, force: true });
    return { webm, ...this.size, cuts: mergeCuts(this.waits, KEEP_OF_WAIT_S) };
  }

  private elapsed(): number {
    return (Date.now() - this.startedAt) / 1000;
  }
}
