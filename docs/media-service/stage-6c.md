# Stage 6c — images, GIF clips and PNG frames

Open **Convert** with a local file or a retained result from **Tasks**.
The full service uses the existing API, SQLite queue and worker. The static
demo still uses prepared files. No new environment variable, database
migration, service or external upload is required.

## Still images

The worker applies EXIF orientation before computing dimensions. Edit either
edge in pixels. The other edge is calculated from the original display ratio,
rounded to the nearest pixel with ties rounded up and a minimum of one pixel.
**Original size** clears the resize request. Enlarging a photo cannot recover
missing detail.

| Setting in `POST /api/conversions` → `parameters` | Behaviour |
| --- | --- |
| `output` | `png`, `webp` or `jpg` for a still source |
| `image_width` or `image_height` | Send one positive integer or omit both. The result may contain up to 24 million pixels. Each WebP edge is limited to 16,383 pixels and each JPEG edge to 65,500. |
| `image_quality` | Integer from 1 to 100 for JPEG and WebP. The controls start at 75 and 80 respectively. PNG omits this parameter. |
| `jpeg_background` | JPEG only. A colour such as `#0000ff` fills transparent areas. The default is white. |

Pillow resolves alpha before Lanczos resizing. PNG and WebP keep alpha.
The thumbnail shows the original against the selected background. Download
the encoded output to inspect compression. Source and result sizes appear in
Tasks. The API rejects incompatible settings before queueing and the worker
checks them again against the file it opens.

## GIF and frame previews

**Preview GIF** and **Preview frame** create regular conversions. The form
uses the same task polling as Tasks. Once the worker verifies the output,
the browser loads `/api/assets/{id}/preview` and downloads the same asset
from `/api/assets/{id}/file`. There is no second encode. Each new preview
uses queue capacity and storage until normal expiry. Changing parameters
hides the previous preview. After a reload, find the result in Tasks.

- For `output=gif`, `start` and `duration` are in seconds. Request 0.1–15 s,
  1–24 `fps` and a `width` of 64–720 pixels. The source limits the actual
  width and clip end. At least two sample times must fit before the end.
  FFmpeg samples the selected interval before splitting frames for palette
  generation and rendering. GIF stores delays in centiseconds. The last delay
  is at least 20 ms, so the displayed duration can differ slightly from the
  request. Read the measured frame count and duration below the preview.
- For `output=frame`, `frame_time` selects a single PNG. Use zero or a time
  strictly before the end of the source. Only zero is available for an unknown
  duration. Video requires the FFmpeg PNG encoder. Decoding begins at a
  preceding keyframe to select the picture visible at the requested time.
  Pillow walks animated GIFs in order, applying per-frame delays and disposal.
  A single-frame GIF is a still image.
- The full service accepts a comma or a point in time fields. The API uses
  numeric seconds. The Tasks screen can reuse a frame for a separate resize
  or JPEG/WebP conversion. A preview does not overwrite the input.

## Reproducible checks

On 15 December 2026 the [service tests](../../tests/test_visual_edits.py)
passed 22 cases on Debian 13 with Python 3.12.16, Pillow 13.0.0 and
FFmpeg 7.1.6. These are separate from the historical
[104-case matrix](converter-matrix.md). The inputs are generated fixtures.

- A 120 × 90 image resized to width 42 produced 42 × 32. A 60 × 120 portrait
  resized to height 91 produced 46 × 91. A 48 × 48 square became 75 × 75.
  A stored 64 × 48 JPEG with EXIF orientation 6 produced an upright 24 × 32 PNG.
- A 120 × 60 PNG resized to 60 × 30 retained sample alpha values 0, 128 and
  255 in both PNG and WebP. The same samples in JPEG matched the selected
  blue background, blended red and opaque red within five channel levels.
- A 24 FPS test video switches from red to blue at 1 s. The 0.75–1.25 s
  selection at 10 FPS produced a 320 × 180 GIF with three red and two blue
  frames, each 100 ms. The PNG checks cover the cut and a rotated recording.
  A GIF with 160, 320 and 80 ms frame delays switches at 0.16 and 0.48 s.
- HTTP tests compare preview and download bytes for GIF and PNG. The
  [Chromium flow](../../scripts/check_converter_ui.py) also checks keyboard
  input, EN/UK state, 320–1440 px layouts, downloaded pixels and history.
  The [demo flow](../../scripts/check_demo_ui.py) checks that the static
  build keeps live editing controls out of prepared conversions.

From the repository root with the development dependencies installed, run

```bash
uv run --no-sync pytest -q tests/test_visual_edits.py
npm --prefix frontend test
npm --prefix frontend run build
uv run --no-sync python scripts/check_converter_ui.py --chromium /usr/bin/chromium
```

Use the path of your Chromium executable. For a manual check in Docker Desktop,
try a transparent PNG, a phone video and an animated GIF with obvious movement.
Check the downloaded files, switch languages and reopen the results in Tasks.

## Palette comparison

One local encode per setting and input on the same Debian and FFmpeg build
on 15 December 2026. Both [prepared inputs](../../frontend/demo-public/demo-assets/)
were sampled from 0 to 2 s at 320 × 180 and 12 FPS. Each output had 24 frames
and a decoded duration of 2 s. The baseline is the service default.
No live download was involved.

| Maximum colours | Dithering | sample-video.mp4 → GIF bytes | RGB error | sample-animation.gif → GIF bytes | RGB error |
| ---: | --- | ---: | ---: | ---: | ---: |
| 256 | sierra2_4a | 258145 | 1.137 | 178246 | 0.010 |
| 128 | sierra2_4a | 233551 | 1.592 | 164063 | 0.837 |
| 256 | bayer | 233147 | 3.182 | 176007 | 2.506 |
| 128 | bayer | 197370 | 3.377 | 148969 | 2.951 |

The comparison varied only `palettegen=max_colors` and `paletteuse=dither`
in [the worker filter](../../backend/service/media.py). File sizes came from
the filesystem. RGB error is the mean absolute difference per 8-bit channel
across all frames. The reference is the same sampled FFmpeg stream converted
to RGB24 before palette generation. Pillow decoded the GIF frames.
The default produced the lowest error on these two inputs. The smaller
variants lost more colour accuracy on this measure. This limited sample
does not establish a universal perceptual quality ranking.
