import assert from "node:assert/strict";
import { test } from "node:test";
import {
  imageDimensions,
  imageOptions,
  visualDefaults,
} from "../src/visual.ts";

test("link both edges to the original proportions, rounding half pixels up", () => {
  const shape = (edge, pixels) =>
    imageDimensions(120, 90, { edge, pixels }, "png");
  assert.deepEqual(shape("width", 42), { width: 42, height: 32, valid: true });
  assert.deepEqual(shape("height", 32), { width: 43, height: 32, valid: true });
  assert.deepEqual(
    imageDimensions(1, 120, { edge: "height", pixels: 2 }, "webp"),
    { width: 1, height: 2, valid: true },
  );
  assert.deepEqual(imageDimensions(120, 90, null, "jpg"), {
    width: 120,
    height: 90,
    valid: true,
  });
});

test("block partial inputs, invalid pixels, oversized results and format limits", () => {
  for (const pixels of ["", 0, -1, 1.2, 5000]) {
    assert.equal(
      imageDimensions(1, 1, { edge: "height", pixels }, "png").valid,
      false,
    );
  }
  assert.equal(imageDimensions(6000, 4000, null, "png").valid, true);
  assert.equal(imageDimensions(16384, 10, null, "webp").valid, false);
  assert.equal(imageDimensions(65501, 10, null, "jpg").valid, false);
});

test("switch formats without leaking irrelevant quality, colour or dimensions", () => {
  const form = visualDefaults(0.36);
  assert.equal(form.duration, "0.36");
  assert.deepEqual(imageOptions(form, "png"), {});
  form.resize = { edge: "height", pixels: 200 };
  form.jpg = 91;
  form.background = "#0000ff";
  assert.deepEqual(imageOptions(form, "jpg", true), {
    image_height: 200,
    image_quality: 91,
    jpeg_background: "#0000ff",
  });
  assert.deepEqual(imageOptions(form, "jpg", false), {
    image_height: 200,
    image_quality: 91,
  });
  assert.deepEqual(imageOptions(form, "webp", true), {
    image_height: 200,
    image_quality: 80,
  });
  form.resize = { edge: "width", pixels: 320 };
  assert.deepEqual(imageOptions(form, "png", true), { image_width: 320 });
});
