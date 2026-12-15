# Stage 6b — video profiles and timed edits

In **Convert**, open a local file or choose **Convert** on a retained result in
**Tasks**. Choose a video or audio output. To keep seconds 2.5 through 7, enter
`2.5` in **Start (seconds)** and `7` in **End (seconds)**. The requested length
is 4.5 seconds. Leave either field blank to use the corresponding file boundary.
Both decimal separators work in the interface. A new source resets the edits.

## Video settings

The profile controls the encoder's constant rate factor (CRF). A lower CRF
targets higher quality within the same codec. Re-encoding can lose detail and
can also make the file larger. **Smaller Video** remains the default.

| Profile | API value | MP4, MOV, MKV · H.264 CRF | WebM · VP9 CRF |
| --- | --- | ---: | ---: |
| Smaller Video | `small` | 25 | 34 |
| Balanced | `balanced` | 22 | 30 |
| Higher quality | `high` | 18 | 26 |

- MP4 uses H.264 in yuv420p, AAC when sound is available and fast start.
  MOV and MKV also use H.264/AAC. WebM uses VP9/Opus. Silent video stays silent.
- **Source resolution** keeps the displayed dimensions. The optional caps are
  640 × 360, 854 × 480, 1280 × 720, 1920 × 1080, 2560 × 1440 and 3840 × 2160.
  A portrait clip uses the same box turned upright. Both edges must fit.
- The worker accounts for rotation and keeps the aspect ratio. FFmpeg scales
  down to even dimensions for 4:2:0 or keeps the original pixels with at most
  one pixel of padding on each odd edge. There is no frame-rate target.
- **Tasks** shows actual source and result byte counts after successful conversion.
  The figures survive a refresh. Earlier history without those fields still opens.

## Conversion contract

The following is the `parameters` object of `POST /api/conversions` for a
one-second MP4 clip. The request also needs the inspected `asset_id`.

```json
{
  "output": "mp4",
  "video_quality": "balanced",
  "max_resolution": 360,
  "trim_start": 0.63,
  "trim_end": 1.63
}
```

- `video_quality` and `max_resolution` are optional for video output only.
  The resolution value is the short edge of one of the boxes above.
- Trim values are numeric positions in seconds on the source timeline.
  For a known duration, valid bounds satisfy `0 ≤ start < end ≤ duration`.
  The server checks them before enqueueing and again against the file at execution.
  Untrimmed conversion remains available if the duration is unknown.
- Timed edits apply to video or audio sources and video or audio outputs.
  Audio extraction requires sound. MP3/M4A keep the bitrate selector.
  GIF output has separate `start`, `duration`, `fps` and `width` fields.
  Older clients sending those fields for other formats still convert the full file.
- One output time window covers the first moving video stream and the first
  audio stream where applicable. Output-side seeking decodes preceding frames,
  so a cut late in a long recording can take time. The existing job limits apply.
- Before publication, the worker probes and fully decodes the result. It checks
  for expected streams and compares a timed edit's container duration with the
  requested length. The tolerance is 0.10 s for codec delay, plus one frame at
  the reported average source FPS for video when known. A missing duration or
  a larger deviation fails the task. A very short interval can contain no frame.
  Variable-rate video and tracks of unequal length can reach these limits.

## Local evidence · 15 December 2026

Debian 13, Python 3.12, FFmpeg 7.1.6, Chromium 158. All inputs were generated
locally by [the fixture builder](../../scripts/conversion_fixtures.py).
These checks do not establish Windows player compatibility on an owner's device.

| Check | Observation |
| --- | --- |
| MP4 trim, resize and download | The 960 × 540, 24 FPS, 2 s source became a 640 × 360 H.264/AAC MP4 at 24 FPS. The 0.63–1.63 s cut ran within one frame of 1 s. |
| Audio and picture | At 1 s in the source, red turns blue and 440 Hz changes to 880 Hz. Decoded RGB and PCM placed the two transitions within one frame of each other in the cut. |
| Source geometry | Portrait, square and ultrawide fixtures fit the requested box. A rotated 960 × 540 track became 360 × 640. A 160 × 90 input stayed 160 × 90 under a 1080p cap. |
| Reuse and failure | The retained cut supplied another audio conversion. A 0.4 s audio track in a 2 s container could not supply a requested 1.5 s WAV. The task failed without publishing a result. |
| Browser | Keyboard submission, EN/UK form state, invalid ranges, 320/390/768/1440 px layouts, actual download, byte counts after reload and MP3 reuse passed. The static demo exposes only prepared samples. |

### One size comparison

On the same system, each row below used the same `build_fixtures()` file
`video.mp4` (160 × 90, 12 FPS, 1.2 s, 25,844 bytes). Each profile ran once
through `media.convert` to MP4 with both trim fields and the resolution cap
omitted. Sizes came from the files' `stat().st_size` after verification.

| Profile | Output bytes |
| --- | ---: |
| Smaller Video | 24,554 |
| Balanced | 26,489 |
| Higher quality | 29,221 |

Each output measured 160 × 90, 12 FPS and 1.207007 s by ffprobe. These sizes
describe a short test pattern and can vary with input content and encoder builds.

## Reproduce

Run from the project root with the locked dependencies, FFmpeg and Chromium
installed. Adjust the Chromium executable path to suit the host.

```bash
uv run --no-sync pytest -q tests/test_media_edits.py tests/test_conversion_matrix.py
npm --prefix frontend test
npm --prefix frontend run build
uv run --no-sync python scripts/check_converter_ui.py --chromium /usr/bin/chromium
```

[Media assertions](../../tests/test_media_edits.py) ·
[Browser scenario](../../scripts/check_converter_ui.py) ·
[Stage 6a matrix](converter-matrix.md)

## Windows acceptance

Use the full local service with a personal clip longer than seven seconds.
Select MP4, Balanced, 720p and seconds 2.5–7. Open the download in Windows
Media Player and check the cut, orientation and sound. Check both byte counts
in **Tasks**. Convert that result to MP3 and check the beginning and end.
Repeat with a small portrait recording under a larger cap. The public preview
does not process personal files. Image and GIF editing are the next checkpoint.
