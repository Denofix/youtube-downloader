import json
import math
import re
import shutil
import subprocess
import warnings
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from PIL import Image, UnidentifiedImageError, features

from . import images
from .errors import ServiceError

Image.MAX_IMAGE_PIXELS = images.MAX_PIXELS
VIDEO = {
    "mp4": ("libx264", "aac"),
    "mkv": ("libx264", "aac"),
    "mov": ("libx264", "aac"),
    "webm": ("libvpx-vp9", "libopus"),
}
VIDEO_CRF = {
    "libx264": {"small": 25, "balanced": 22, "high": 18},
    "libvpx-vp9": {"small": 34, "balanced": 30, "high": 26},
}
# Maximum long edge for each short-edge setting, including portrait video.
VIDEO_LIMITS = {360: 640, 480: 854, 720: 1280, 1080: 1920, 1440: 2560, 2160: 3840}
AUDIO = {"mp3": "libmp3lame", "m4a": "aac", "wav": "pcm_s16le", "flac": "flac", "ogg": "libvorbis"}


def run(args, timeout=120):
    try:
        return subprocess.run(
            args, check=True, capture_output=True, text=True, timeout=timeout
        ).stdout
    except (subprocess.SubprocessError, OSError):
        raise ServiceError(
            "media_tool_error",
            "The media tool could not process this file. Check that it is complete and supported.",
        ) from None


@lru_cache(maxsize=1)
def encoders():
    if not shutil.which("ffmpeg"):
        return set()
    text = run(["ffmpeg", "-hide_banner", "-encoders"], 10)
    return {m.group(1) for m in re.finditer(r"^\s*[VAS][A-Z.]{5}\s+(\S+)", text, re.M)}


def probe(path: Path):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as image:
                if image.format not in {"JPEG", "PNG", "WEBP", "GIF"}:
                    raise ServiceError("image_unsupported", "Use JPEG, PNG, WebP or GIF images.")
                frames = getattr(image, "n_frames", 1)
                if image.width * image.height > Image.MAX_IMAGE_PIXELS or frames > 500:
                    raise ServiceError(
                        "image_limit", "The image exceeds the 24 megapixel or 500 frame limit."
                    )
                if frames > 1 and image.format != "GIF":
                    raise ServiceError(
                        "unsupported_animation", "Use an animated GIF or a video for animation."
                    )
                orientation = image.getexif().get(274, 1)
                display_size = (
                    (image.height, image.width) if orientation in {5, 6, 7, 8} else image.size
                )
                metadata = {
                    "kind": "animation" if frames > 1 else "image",
                    "format": image.format.lower(),
                    "width": image.width,
                    "height": image.height,
                    "display_width": display_size[0],
                    "display_height": display_size[1],
                    "frames": frames,
                    "has_audio": False,
                    "transparent": "A" in image.getbands() or "transparency" in image.info,
                }
                duration_ms = 0
                # Verify actual pixels, not just headers/checksums, before publishing an asset.
                for frame in range(frames):
                    image.seek(frame)
                    image.load()
                    duration_ms += image.info.get("duration", 0)
                if frames > 1:
                    metadata["duration"] = duration_ms / 1000 or None
                return metadata
    except UnidentifiedImageError:
        pass
    except (OSError, SyntaxError, EOFError, ValueError):
        raise ServiceError("invalid_image", "This image is incomplete or damaged.") from None
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ServiceError("image_limit", "This image exceeds the pixel limit.") from None
    data = json.loads(
        run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                str(path),
            ],
            20,
        )
    )
    streams = data.get("streams", [])
    video = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video and not audio:
        raise ServiceError("unsupported_file", "No supported video, audio or image was found.")
    duration = float(data.get("format", {}).get("duration") or 0)
    if duration > 7200 or (video and video.get("width", 0) * video.get("height", 0) > 24_000_000):
        raise ServiceError("media_limit", "The file exceeds the two hour or 24 megapixel limit.")
    rotation = 0
    if video:
        rotation = float(video.get("tags", {}).get("rotate") or 0)
        for side_data in video.get("side_data_list", []):
            if side_data.get("rotation") is not None:
                rotation = float(side_data["rotation"])
                break
    rotated = abs(rotation) % 180 == 90
    fps = video.get("avg_frame_rate", "0/1") if video else "0/1"
    fps = float(Fraction(fps)) if fps not in {"0/0", "N/A"} else None
    return {
        "kind": "video" if video else "audio",
        "format": data.get("format", {}).get("format_name"),
        "duration": duration or None,
        "width": video.get("width") if video else None,
        "height": video.get("height") if video else None,
        "display_width": video.get("height" if rotated else "width") if video else None,
        "display_height": video.get("width" if rotated else "height") if video else None,
        "rotation": rotation,
        "fps": fps or None,
        "video_codec": video.get("codec_name") if video else None,
        "pixel_format": video.get("pix_fmt") if video else None,
        "video_profile": video.get("profile") if video else None,
        "audio_codec": audio.get("codec_name") if audio else None,
        "audio_profile": audio.get("profile") if audio else None,
        "audio_channels": audio.get("channels") if audio else None,
        "has_audio": audio is not None,
    }


def capabilities(metadata):
    available, result, kind = encoders(), [], metadata["kind"]
    if kind == "image":
        for fmt in images.FORMATS:
            if fmt != "webp" or features.check("webp"):
                result.append(
                    {"id": fmt, "label": "Convert image to " + fmt.upper(), "transcoding": True}
                )
    if kind in {"video", "animation"}:
        for fmt, (codec, audio_codec) in VIDEO.items():
            if codec in available and (not metadata["has_audio"] or audio_codec in available):
                result.append(
                    {"id": fmt, "label": "Encode video as " + fmt.upper(), "transcoding": True}
                )
        if "gif" in available:
            result.append({"id": "gif", "label": "Create a short GIF clip", "transcoding": True})
        if kind == "animation" or "png" in available:
            result.append({"id": "frame", "label": "Extract one frame as PNG", "transcoding": True})
    if metadata["has_audio"]:
        for fmt, codec in AUDIO.items():
            if codec in available:
                result.append(
                    {
                        "id": fmt,
                        "label": ("Extract" if kind == "video" else "Convert")
                        + " audio to "
                        + fmt.upper(),
                        "transcoding": True,
                    }
                )
    return result


def gif_window(metadata, parameters):
    start, length, fps = parameters["start"], parameters["duration"], parameters["fps"]
    if metadata.get("duration"):
        length = min(length, metadata["duration"] - start)
    if length <= 0:
        raise ServiceError("invalid_clip", "The GIF start must be inside the source duration.")
    # Sample at 0, 1/fps, ... strictly before the end. GIF delays use centiseconds.
    frames = math.ceil(round(length * fps, 9))
    if frames < 2:
        raise ServiceError(
            "short_gif", "Choose a longer interval or increase the frame rate for a GIF."
        )
    final_delay = max(2, round(length * 100) - round((frames - 1) * 100 / fps))
    return frames, final_delay


def validate_conversion(metadata, parameters):
    """Check the operation and return (start, length) in seconds for timed edits."""
    if parameters["output"] not in {p["id"] for p in capabilities(metadata)}:
        raise ServiceError(
            "incompatible_conversion",
            "This operation is not supported for this file or the installed codecs.",
        )
    fmt = parameters["output"]
    images.validate_options(metadata, parameters)
    if fmt == "gif":
        gif_window(metadata, parameters)
    moment = parameters.get("frame_time")
    if moment is not None and (
        fmt != "frame" or not (moment == 0 or 0 < moment < (metadata.get("duration") or 0))
    ):
        raise ServiceError("invalid_frame", "Choose a frame inside the source duration.")
    quality, limit = parameters.get("video_quality"), parameters.get("max_resolution")
    if quality is not None or limit is not None:
        if (
            fmt not in VIDEO
            or (quality is not None and quality not in VIDEO_CRF[VIDEO[fmt][0]])
            or (limit is not None and limit not in VIDEO_LIMITS)
        ):
            raise ServiceError("invalid_parameters", "Choose a supported video profile and size.")
    if parameters.get("trim_start") is None and parameters.get("trim_end") is None:
        return None
    duration = metadata.get("duration")
    start = parameters.get("trim_start") or 0
    end = parameters.get("trim_end")
    if end is None:
        end = duration
    if (
        metadata["kind"] not in {"video", "audio"}
        or (fmt not in VIDEO and fmt not in AUDIO)
        or not duration
        or not 0 <= start < end <= duration
    ):
        raise ServiceError(
            "invalid_trim", "Choose a start before the end within the source duration."
        )
    return start, end - start


def video_filter(metadata, limit):
    # FFmpeg autorotates before filtering. Bound both edges, even for ultrawide sources.
    if limit:
        width, height = metadata["display_width"], metadata["display_height"]
        ratio = min(VIDEO_LIMITS[limit] / max(width, height), limit / min(width, height))
        if ratio < 1:
            # Scale preserves display aspect via sample aspect ratio after even rounding.
            w, h = (max(2, 2 * round(edge * ratio / 2)) for edge in (width, height))
            return f"scale={w}:{h}:flags=lanczos"
    # Keep original pixels and add at most one border pixel per odd edge for 4:2:0.
    return "pad=ceil(iw/2)*2:ceil(ih/2)*2"


def video_options(fmt, metadata, parameters):
    codec, audio = VIDEO[fmt]
    quality = parameters.get("video_quality") or "small"
    args = [
        "-map",
        "0:V:0",
        "-map",
        "0:a:0?",
        "-vf",
        video_filter(metadata, parameters.get("max_resolution")),
        "-pix_fmt",
        "yuv420p",
        "-fps_mode",
        "passthrough",
        "-c:v",
        codec,
        "-crf",
        str(VIDEO_CRF[codec][quality]),
        "-c:a",
        audio,
    ]
    args += ["-b:v", "0"] if fmt == "webm" else ["-preset", "fast"]
    if fmt == "mp4":
        args += ["-movflags", "+faststart"]
    return args


def gif_options(metadata, parameters):
    width = min(parameters["width"], metadata.get("display_width") or metadata["width"])
    frames, final_delay = gif_window(metadata, parameters)
    # GIF input is decoded from its beginning to preserve the frame active at the cut.
    offset = ""
    if metadata["kind"] == "animation":
        offset = f"settb=AVTB,setpts=PTS-{parameters['start']:.6f}/TB,"
    # Bound the frames before the split. Palette generation otherwise buffers the entire
    # recording and uses colours from outside the selected interval.
    graph = (
        f"[0:V:0]{offset}fps={parameters['fps']}:start_time=0:round=up,"
        f"trim=end_frame={frames},scale={width}:-1:flags=lanczos,split[a][b];"
        "[a]palettegen[p];[b][p]paletteuse"
    )
    return [
        "-filter_complex_threads",
        "1",
        "-filter_complex",
        graph,
        "-an",
        "-loop",
        "0",
        "-final_delay",
        str(final_delay),
    ]


def convert(source: Path, metadata, parameters, directory: Path):
    window = validate_conversion(metadata, parameters)
    fmt = parameters["output"]
    target = directory / ("frame.png" if fmt == "frame" else "result." + fmt)
    moment = parameters.get("frame_time") or 0
    if metadata["kind"] == "image":
        images.convert(source, target, metadata, parameters)
    elif fmt == "frame" and metadata["kind"] == "animation":
        images.gif_frame(source, target, moment)
    else:
        args = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-y",
            "-protocol_whitelist",
            "file,pipe",
            "-threads",
            "2",
        ]
        if fmt in {"gif", "frame"} and metadata["kind"] == "video":
            # Retain the preceding keyframe and decode through the selected instant.
            start = parameters["start"] if fmt == "gif" else moment
            args += ["-ss", f"{start:.6f}", "-noaccurate_seek"]
        if fmt == "gif" and metadata["kind"] == "animation":
            args += ["-min_delay", "0"]
        args += ["-i", str(source)]
        if window:
            # Apply one output time window to all mapped streams, including non-keyframe cuts.
            start, length = window
            args += ["-ss", f"{start:.6f}", "-t", f"{length:.6f}", "-map_chapters", "-1"]
        if fmt == "gif":
            args += gif_options(metadata, parameters)
        elif fmt == "frame":
            # Round timestamps up so the first sample uses the last frame at or before t=0.
            args += [
                "-map",
                "0:V:0",
                "-vf",
                "fps=1:start_time=0:round=up",
                "-frames:v",
                "1",
                "-c:v",
                "png",
            ]
        elif fmt in AUDIO:
            args += ["-map", "0:a:0", "-vn", "-c:a", AUDIO[fmt]]
            if fmt in {"mp3", "m4a"}:
                args += ["-b:a", str(parameters["bitrate"]) + "k"]
        else:
            args += video_options(fmt, metadata, parameters)
        args += ["-map_metadata", "-1", "-threads", "2", str(target)]
        run(args, 1700)
        if fmt == "frame" and not target.is_file():
            raise ServiceError(
                "invalid_frame", "No frame was found at this time. Try an earlier moment."
            )
    result = verify(target)
    if fmt == "gif" and result["kind"] != "animation":
        raise ServiceError(
            "short_gif", "Choose a longer interval or increase the frame rate for a GIF."
        )
    if fmt == "frame" and (result["kind"] != "image" or result["format"] != "png"):
        raise ServiceError("invalid_result", "The extracted frame must be a single PNG.")
    if fmt in images.FORMATS and (result["width"], result["height"]) != images.output_size(
        metadata, parameters
    ):
        raise ServiceError(
            "invalid_result", "The image dimensions do not match the requested size."
        )
    if (fmt in AUDIO or (fmt in VIDEO and metadata["has_audio"])) and not result["has_audio"]:
        raise ServiceError("invalid_result", "The result has no audio stream.")
    if fmt in VIDEO and result["kind"] != "video":
        raise ServiceError("invalid_result", "The result has no video stream.")
    if window:
        _, expected = window
        fps = metadata.get("fps") if fmt in VIDEO else None
        tolerance = 0.1 + (1 / fps if fps else 0)
        if not result.get("duration") or abs(result["duration"] - expected) > tolerance:
            raise ServiceError(
                "invalid_result", "The result does not match the requested duration."
            )
    return target, result


def verify_selected_source(path, choice, profile, directory, report):
    report("verifying")
    # Compatible delivery decodes while encoding and fully verifies the final MP4.
    metadata = probe(path) if profile == "compatible" else verify(path)
    if choice["has_audio"] and not choice.get("audio_unknown") and not metadata["has_audio"]:
        raise ServiceError("invalid_result", "The result is missing its selected audio stream.")
    if profile != "mp3" and any(
        choice.get(dimension) and metadata.get(dimension) != choice[dimension]
        for dimension in ("width", "height")
    ):
        raise ServiceError(
            "quality_mismatch", "The result does not match the selected resolution. Analyze again."
        )
    if profile == "compatible":
        report("converting")
        original = path
        path, metadata = compatible_video(original, metadata, directory)
        original.unlink()
        report("verifying")
    return path, metadata


def compatible_video(source: Path, metadata, directory: Path):
    """Deliver an MP4 that does not require an HEVC/10-bit decoder on the client."""
    if metadata["kind"] != "video" or not metadata["has_audio"]:
        raise ServiceError(
            "no_audio", "A compatible video result requires both video and clip audio."
        )
    if not {"libx264", "aac"}.issubset(encoders()):
        raise ServiceError(
            "missing_encoder",
            "Compatible MP4 delivery requires H.264 and AAC encoders. Check server diagnostics.",
        )
    target = directory / "compatible.mp4"
    copy = (
        metadata["video_codec"] == "h264"
        and metadata.get("pixel_format") == "yuv420p"
        and metadata.get("video_profile") in {"High", "Main", "Baseline", "Constrained Baseline"}
        and metadata["audio_codec"] == "aac"
        and metadata.get("audio_profile") == "LC"
        and (metadata.get("audio_channels") or 99) <= 2
    )
    encoding = (
        ["-c", "copy"]
        if copy
        else [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-profile:v",
            "high",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-profile:a",
            "aac_low",
            "-b:a",
            "192k",
            "-ac",
            "2",
        ]
    )
    run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-xerror",
            "-nostdin",
            "-y",
            "-protocol_whitelist",
            "file,pipe",
            "-threads",
            "2",
            "-noautorotate",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            *encoding,
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-movflags",
            "+faststart",
            "-threads",
            "2",
            str(target),
        ],
        1700,
    )
    result = verify(target)
    if (
        result["kind"] != "video"
        or not result["has_audio"]
        or result["video_codec"] != "h264"
        or result["audio_codec"] != "aac"
        or result.get("pixel_format") != "yuv420p"
        or any(result.get(key) != metadata.get(key) for key in ("width", "height"))
    ):
        raise ServiceError(
            "invalid_result",
            "The compatible result does not match the required video, audio or selected dimensions.",
        )
    return target, result


def verify(path):
    metadata = probe(path)
    if metadata["kind"] != "image":
        run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-xerror",
                "-nostdin",
                "-protocol_whitelist",
                "file,pipe",
                "-threads",
                "2",
                "-i",
                str(path),
                "-map",
                "0:v:0?",
                "-map",
                "0:a:0?",
                "-f",
                "null",
                "-",
            ],
            1700,
        )
    return metadata


def safe_name(title, extension, descriptor=""):
    suffix = " - " + descriptor if descriptor else ""
    stem = (
        re.sub(r"[^\w .()-]", "_", title, flags=re.UNICODE).strip(" .")[: 100 - len(suffix)]
        or "media"
    )
    return stem + suffix + extension
