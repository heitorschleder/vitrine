import { expect, test } from "@playwright/test";

import { FRAME, gifFilters, mergeCuts, sceneFilter } from "../src/video.js";

test.describe("mergeCuts", () => {
  test("shrinks a wait to the time kept at each end", () => {
    expect(mergeCuts([{ start: 10, end: 40 }], 0.5)).toEqual([{ start: 10.5, end: 39.5 }]);
  });

  test("drops waits too short to cut", () => {
    expect(mergeCuts([{ start: 10, end: 10.8 }], 0.5)).toEqual([]);
  });

  test("sorts and joins overlapping waits", () => {
    expect(
      mergeCuts(
        [
          { start: 30, end: 50 },
          { start: 5, end: 20 },
          { start: 18, end: 25 },
        ],
        0.5,
      ),
    ).toEqual([
      { start: 5.5, end: 24.5 },
      { start: 30.5, end: 49.5 },
    ]);
  });
});

test.describe("sceneFilter", () => {
  test("a scene without cuts is set to the frame rate and padded to the frame", () => {
    expect(sceneFilter({ width: 1280, height: 720, cuts: [] })).toBe(
      `fps=25,pad=${FRAME.width}:${FRAME.height}:(ow-iw)/2:(oh-ih)/2:color=${FRAME.background}`,
    );
  });

  test("cut ranges are dropped and the timestamps closed up", () => {
    const filter = sceneFilter({
      width: 390,
      height: 720,
      cuts: [
        { start: 5.5, end: 24.5 },
        { start: 30.5, end: 49.5 },
      ],
    });
    expect(filter).toBe(
      "fps=25,select='not(between(t\\,5.500\\,24.500)+between(t\\,30.500\\,49.500))',setpts=N/FRAME_RATE/TB," +
        `pad=${FRAME.width}:${FRAME.height}:(ow-iw)/2:(oh-ih)/2:color=${FRAME.background}`,
    );
  });

  test("refuses a scene larger than the frame", () => {
    expect(() => sceneFilter({ width: 1440, height: 720, cuts: [] })).toThrow(/larger than the 1280x720 frame/);
  });
});

test("gifFilters scales, then builds and applies one palette", () => {
  expect(gifFilters(960, 8)).toEqual({
    palette: "fps=8,scale=960:-1:flags=lanczos,palettegen=stats_mode=diff",
    apply: "fps=8,scale=960:-1:flags=lanczos [x]; [x][1:v] paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle",
  });
});
