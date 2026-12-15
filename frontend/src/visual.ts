import type { Task } from "./api";

type Edge = "width" | "height";
type Resize = { edge: Edge; pixels: number | "" };

export function visualDefaults(duration?: number, sourceWidth?: number) {
  return {
    resize: null as Resize | null,
    jpg: 75,
    webp: 80,
    background: "#ffffff",
    frameTime: "0",
    start: "0",
    duration: String(Math.max(0.1, Math.min(5, duration || 5))),
    fps: 12,
    width: Math.max(64, Math.min(480, sourceWidth || 480)),
    preview: null as { key: string; task: Task } | null,
  };
}

export type VisualSettings = ReturnType<typeof visualDefaults>;

// Always derive the other edge from the original to avoid cumulative rounding.
export function imageDimensions(
  w: number,
  h: number,
  resize: Resize | null,
  format: string,
) {
  let width: number | "" = w;
  let height: number | "" = h;
  if (resize?.edge === "width") {
    width = resize.pixels;
    height = width && Math.max(1, Math.round((width * h) / w));
  } else if (resize?.edge === "height") {
    height = resize.pixels;
    width = height && Math.max(1, Math.round((height * w) / h));
  }
  const limit =
    format === "webp" ? 16383 : format === "jpg" ? 65500 : 24_000_000;
  const valid =
    typeof width === "number" &&
    typeof height === "number" &&
    Number.isInteger(width) &&
    Number.isInteger(height) &&
    width > 0 &&
    height > 0 &&
    width <= limit &&
    height <= limit &&
    width * height <= 24_000_000;
  return { width, height, valid };
}

export function imageOptions(
  form: VisualSettings,
  format: string,
  transparent?: boolean,
) {
  const resize = form.resize;
  return {
    ...(resize && {
      [resize.edge === "width" ? "image_width" : "image_height"]: resize.pixels,
    }),
    ...((format === "jpg" || format === "webp") && {
      image_quality: form[format],
    }),
    ...(format === "jpg" &&
      transparent && { jpeg_background: form.background }),
  };
}
