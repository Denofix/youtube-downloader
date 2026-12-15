"""Stage 6b. Verify the requested interval using picture and sound from real files."""

import array
import subprocess

import pytest
from conftest import work
from conversion_fixtures import build_edit_source, ffmpeg, rotate_track
from service import media
from service.api import Parameters
from test_api_and_queue import inspect


@pytest.fixture(scope="session")
def edit_source(tmp_path_factory):
    return build_edit_source(tmp_path_factory.mktemp("edits") / "signal.mp4")


def convert(path, tmp_path, output="mp4", **options):
    params = Parameters(output=output, **options).model_dump()
    return media.convert(path, media.probe(path), params, tmp_path)


def decode(path, *args):
    return subprocess.check_output(
        ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), *args, "-"], timeout=30
    )


def pitch_change(path):
    # Count rising zero crossings per 20 ms. 440 Hz gives 8-9, 880 Hz gives 17-18.
    samples = array.array("h", decode(path, "-vn", "-ar", "8000", "-ac", "1", "-f", "s16le"))
    windows = [samples[i : i + 160] for i in range(0, len(samples) - 159, 160)]
    counts = [sum(a <= 0 < b for a, b in zip(w, w[1:])) for w in windows]
    assert 7 <= counts[5] <= 10 and 16 <= counts[-5] <= 19
    return next(i for i, count in enumerate(counts) if count >= 13) * 0.02


def test_trim_both_streams_and_compare_real_bytes(client, store, edit_source, tmp_path):
    asset = inspect(client, store, edit_source)
    params = dict(
        output="mp4", video_quality="balanced", max_resolution=360, trim_start=0.63, trim_end=1.63
    )
    queued = client.post("/api/conversions", json={"asset_id": asset["id"], "parameters": params})
    assert queued.status_code == 202
    job = work(store)
    assert job["state"] == "completed", job
    result = client.get("/api/tasks/" + job["id"]).json()["result"]
    output = tmp_path / "cut.mp4"
    output.write_bytes(client.get("/api/assets/" + result["asset_id"] + "/file").content)
    assert result["source_bytes"] == edit_source.stat().st_size
    assert result["result_bytes"] == output.stat().st_size > 0
    info = media.probe(output)
    assert (info["width"], info["height"], info["fps"]) == (640, 360, 24)
    assert (info["video_codec"], info["pixel_format"], info["audio_codec"]) == (
        "h264",
        "yuv420p",
        "aac",
    )
    assert info["duration"] == pytest.approx(1, abs=1 / 24)
    # The first 0.37 s should be red with a low tone, then blue with a high tone.
    pixels = decode(output, "-an", "-vf", "scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo")
    assert pixels[0] > 200 and pixels[-1] > 200
    change = next(i for i, blue in enumerate(pixels[2::3]) if blue > 200) / 24
    assert change == pytest.approx(0.37, abs=1 / 24)
    assert pitch_change(output) == pytest.approx(change, abs=1 / 24)
    # An audio-only operation can reuse the delivered clip.
    queued = client.post(
        "/api/conversions",
        json={"asset_id": result["asset_id"], "parameters": {"output": "wav", "trim_end": 0.25}},
    )
    assert queued.status_code == 202
    audio = work(store)["result"]
    assert audio["source_bytes"] == result["result_bytes"]
    assert audio["result_bytes"] > audio["source_bytes"]
    assert store.asset(audio["asset_id"])["metadata"]["duration"] == pytest.approx(0.25, abs=0.001)


@pytest.mark.parametrize("output", ["mp3", "m4a", "wav", "flac", "ogg"])
def test_extract_audio_window(edit_source, tmp_path, output):
    path, info = convert(edit_source, tmp_path, output, trim_start=0.63, trim_end=1.63)
    assert info["kind"] == "audio"
    assert info["duration"] == pytest.approx(1, abs=0.1)
    assert pitch_change(path) == pytest.approx(0.37, abs=0.04)


@pytest.mark.parametrize(
    ("options", "length"),
    [
        ({"trim_start": 0.75}, 1.25),
        ({"trim_end": 1.5}, 1.5),
        ({"trim_start": 0, "trim_end": 2}, 2),
    ],
)
def test_audio_input_with_open_boundaries(edit_source, tmp_path, options, length):
    audio = tmp_path / "input.wav"
    ffmpeg("-i", edit_source, "-t", "2", "-vn", audio)
    _, info = convert(audio, tmp_path, "flac", **options)
    assert info["duration"] == pytest.approx(length, abs=0.001)


@pytest.mark.parametrize(
    ("fmt", "quality", "crf"),
    [
        ("mp4", "small", 25),
        ("mov", "balanced", 22),
        ("mkv", "high", 18),
        ("webm", "small", 34),
        ("webm", "balanced", 30),
        ("webm", "high", 26),
    ],
)
def test_profiles_and_no_upscale(files, tmp_path, fmt, quality, crf):
    path = files / "sample.mp4"
    opts = dict(video_quality=quality, max_resolution=1080)
    args = media.video_options(fmt, media.probe(path), opts)
    assert args[args.index("-crf") + 1] == str(crf)
    _, info = convert(path, tmp_path, fmt, **opts)
    assert (info["width"], info["height"], info["fps"]) == (160, 90, 12)
    assert info["audio_codec"] == ("opus" if fmt == "webm" else "aac")


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        ("480x800", (360, 600)),
        ("1000x400", (640, 256)),
        ("500x500", (360, 360)),
    ],
)
def test_fit_both_edges_and_keep_silent_video(size, expected, tmp_path):
    path = tmp_path / "silent.mp4"
    ffmpeg("-f", "lavfi", "-i", f"color=green:s={size}:r=25:d=0.8", "-c:v", "libx264", path)
    _, result = convert(path, tmp_path, max_resolution=360, trim_start=0.2)
    assert (result["width"], result["height"]) == expected
    assert not result["has_audio"] and result["fps"] == 25


def test_fit_rotated_track_after_autorotation(edit_source, tmp_path):
    source = rotate_track(edit_source, tmp_path / "phone.mp4")
    _, result = convert(source, tmp_path, max_resolution=360, trim_end=0.5)
    assert (result["display_width"], result["display_height"]) == (360, 640)
    assert result["fps"] == 24 and result["has_audio"]


def test_short_audio_track_cannot_satisfy_long_clip(client, store, edit_source, tmp_path):
    # The container advertises two seconds but the audio ends after 0.4 s.
    source = tmp_path / "short-track.mp4"
    ffmpeg(
        "-i",
        edit_source,
        "-t",
        "0.4",
        "-i",
        edit_source,
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c",
        "copy",
        source,
    )
    asset = inspect(client, store, source)
    response = client.post(
        "/api/conversions",
        json={"asset_id": asset["id"], "parameters": {"output": "wav", "trim_end": 1.5}},
    )
    assert response.status_code == 202
    finished = work(store)
    assert finished["state"] == "failed" and not finished["result"]
    assert finished["error"]["code"] == "invalid_result"


def test_old_payload_does_not_trim_to_gif_duration(files, tmp_path):
    path = files / "sample.mp4"
    metadata = media.probe(path)
    old = dict(output="mp4", start=0.9, duration=0.1, fps=6, width=64)
    _, result = media.convert(path, metadata, old, tmp_path)
    assert result["duration"] == pytest.approx(metadata["duration"], abs=0.1)
    assert result["fps"] == 12 and result["width"] == 160
    assert media.video_options("mp4", metadata, old) == media.video_options(
        "mp4", metadata, {"video_quality": "small"}
    )


def test_invalid_options_never_enter_queue(client, store, files):
    asset = inspect(client, store, files / "sample.mp4")
    for options in (
        {"trim_start": -1},
        {"trim_start": True},
        {"trim_end": "NaN"},
        {"trim_end": 7201},
        {"trim_start": 0.5, "trim_end": 0.5},
        {"trim_start": 0.5, "trim_end": 0.1},
        {"trim_start": asset["metadata"]["duration"]},
        {"trim_end": 3},
        {"max_resolution": 450},
        {"video_quality": "lossless"},
        {"output": "mp3", "video_quality": "small"},
        {"output": "mp3", "max_resolution": 720},
        {"output": "gif", "trim_end": 1},
    ):
        response = client.post(
            "/api/conversions",
            json={"asset_id": asset["id"], "parameters": {"output": "mp4", **options}},
        )
        assert response.status_code in {400, 422}, options
    assert store.claim() is None


def test_validate_against_current_source(files, tmp_path):
    path = files / "sample.mp4"
    info = media.probe(path)
    for duration in (None, 0.5):
        with pytest.raises(media.ServiceError) as exc:
            media.convert(
                path, dict(info, duration=duration), {"output": "mp4", "trim_end": 1}, tmp_path
            )
        assert exc.value.code == "invalid_trim"
