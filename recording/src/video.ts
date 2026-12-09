import { execFileSync } from "node:child_process";
import { copyFileSync, mkdtempSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";

/** Every scene is placed on this frame; the wallet's phone-sized page sits in the middle. */
export const FRAME = { width: 1280, height: 720, background: "0xf4f4f2" } as const;
const FPS = 25;

/** Seconds from the start of a scene's video. */
export interface Range {
  start: number;
  end: number;
}

/**
 * The parts of the waits to cut: each wait keeps `keepS` seconds at both ends, so the viewer sees the
 * spinner start and the answer arrive. Waits too short to shrink are left alone; overlapping ones join.
 */
export function mergeCuts(waits: Range[], keepS: number): Range[] {
  const sorted = [...waits].sort((a, b) => a.start - b.start);
  const joined: Range[] = [];
  for (const wait of sorted) {
    const last = joined.at(-1);
    if (last && wait.start <= last.end) last.end = Math.max(last.end, wait.end);
    else joined.push({ ...wait });
  }
  return joined
    .map((wait) => ({ start: wait.start + keepS, end: wait.end - keepS }))
    .filter((cut) => cut.end - cut.start > 0);
}

export interface SceneVideo {
  width: number;
  height: number;
  cuts: Range[];
}

/** ffmpeg filter for one scene: constant frame rate, cuts removed, centred on the frame. */
export function sceneFilter({ width, height, cuts }: SceneVideo): string {
  if (width > FRAME.width || height > FRAME.height) {
    throw new Error(`a ${width}x${height} scene is larger than the ${FRAME.width}x${FRAME.height} frame`);
  }
  const parts = [`fps=${FPS}`];
  if (cuts.length > 0) {
    const ranges = cuts.map((cut) => `between(t\\,${cut.start.toFixed(3)}\\,${cut.end.toFixed(3)})`).join("+");
    parts.push(`select='not(${ranges})'`, "setpts=N/FRAME_RATE/TB");
  }
  parts.push(`pad=${FRAME.width}:${FRAME.height}:(ow-iw)/2:(oh-ih)/2:color=${FRAME.background}`);
  return parts.join(",");
}

/**
 * The two GIF passes: a palette from the frames that change (keeps UI text crisp), then the frames
 * mapped to it, redrawing only the changed rectangle to keep the file small.
 */
export function gifFilters(width: number, fps: number): { palette: string; apply: string } {
  const base = `fps=${fps},scale=${width}:-1:flags=lanczos`;
  return {
    palette: `${base},palettegen=stats_mode=diff`,
    apply: `${base} [x]; [x][1:v] paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle`,
  };
}

const ffmpeg = (args: string[]) => execFileSync("ffmpeg", ["-loglevel", "error", "-y", ...args], { stdio: "inherit" });

/**
 * Joins the scenes' videos into `mp4`, then makes `gif` from it. Both are built aside and put in place
 * only when the GIF is under `maxGifBytes`, so a failed run leaves the previous files alone. The scenes'
 * videos are deleted either way.
 */
export function assemble(
  scenes: (SceneVideo & { webm: string })[],
  out: { mp4: string; gif: string; gifWidth: number; gifFps: number; maxGifBytes: number },
): void {
  const work = mkdtempSync(join(tmpdir(), "vitrine-recording-"));
  try {
    const parts = scenes.map((scene, index) => {
      const part = join(work, `scene-${index}.mp4`);
      ffmpeg(["-i", scene.webm, "-vf", sceneFilter(scene), "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", part]);
      return part;
    });
    const list = join(work, "scenes.txt");
    writeFileSync(list, parts.map((part) => `file '${part}'`).join("\n"));
    const mp4 = join(work, "journey.mp4");
    const gif = join(work, "journey.gif");
    ffmpeg(["-f", "concat", "-safe", "0", "-i", list, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "24", "-movflags", "+faststart", mp4]);
    const { palette, apply } = gifFilters(out.gifWidth, out.gifFps);
    const png = join(work, "palette.png");
    ffmpeg(["-i", mp4, "-vf", palette, png]);
    ffmpeg(["-i", mp4, "-i", png, "-lavfi", apply, "-loop", "0", gif]);
    const size = statSync(gif).size;
    if (size >= out.maxGifBytes) {
      throw new Error(`the GIF is ${(size / 2 ** 20).toFixed(1)} MB, over the ${(out.maxGifBytes / 2 ** 20).toFixed(0)} MB limit; lower its width or fps`);
    }
    copyFileSync(mp4, out.mp4);
    copyFileSync(gif, out.gif);
  } finally {
    rmSync(work, { recursive: true, force: true });
    for (const scene of scenes) rmSync(dirname(scene.webm), { recursive: true, force: true });
  }
}
