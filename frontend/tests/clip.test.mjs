import assert from "node:assert/strict";
import { test } from "node:test";
import { clipWindow } from "../src/clip.ts";

test("omit empty bounds and keep the exact end time", () => {
  assert.deepEqual(clipWindow(" ", "", 8), { seconds: 8, parameters: {} });
  assert.deepEqual(clipWindow("1,25", "", 8), {
    seconds: 6.75,
    parameters: { trim_start: 1.25 },
  });
  assert.deepEqual(clipWindow("", ".73", 8), {
    seconds: 0.73,
    parameters: { trim_end: 0.73 },
  });
  assert.deepEqual(clipWindow(" 0,63 ", "1.63", 2), {
    seconds: 1,
    parameters: { trim_start: 0.63, trim_end: 1.63 },
  });
});

test("invalid, reversed and out-of-range times cannot request the whole file", () => {
  for (const value of [
    "-1",
    "1:01",
    "1,2,3",
    "0.0000001",
    "Infinity",
    "2s",
    "1e0",
    ".",
    "NaN",
  ]) {
    assert.equal(clipWindow(value, "", 8), null);
    assert.equal(clipWindow("", value, 8), null);
  }
  for (const [start, end] of [
    ["8", ""],
    ["1", "1"],
    ["2", "1"],
    ["", "8.1"],
    ["", "0"],
  ]) {
    assert.equal(clipWindow(start, end, 8), null);
  }
});
