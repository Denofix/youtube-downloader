"""Still-image operations. Dimensions always refer to the image after EXIF rotation."""

import re

from PIL import Image, ImageOps

from .errors import ServiceError

FORMATS = {"png": "PNG", "jpg": "JPEG", "webp": "WEBP"}
MAX_PIXELS = 24_000_000
MAX_EDGE = {"webp": 16383, "jpg": 65500, "png": MAX_PIXELS}


def output_size(metadata, params):
    width = metadata.get("display_width") or metadata["width"]
    height = metadata.get("display_height") or metadata["height"]
    w, h = params.get("image_width"), params.get("image_height")
    if w is not None and h is not None:
        raise ServiceError("invalid_parameters", "Set one edge to keep the image proportions.")
    # Round half up, just like the linked dimension fields in the browser.
    if w is not None:
        width, height = w, max(1, (w * height + width // 2) // width)
    elif h is not None:
        width, height = max(1, (h * width + height // 2) // height), h
    if (
        min(width, height) < 1
        or width * height > MAX_PIXELS
        or max(width, height) > MAX_EDGE[params["output"]]
    ):
        raise ServiceError(
            "image_size", "Choose smaller dimensions within the image and format limits."
        )
    return width, height


def validate_options(metadata, params):
    fmt = params["output"]
    quality = params.get("image_quality")
    background = params.get("jpeg_background")
    if (
        (
            fmt not in FORMATS
            and (params.get("image_width") is not None or params.get("image_height") is not None)
        )
        or (quality is not None and (fmt not in {"jpg", "webp"} or not 1 <= quality <= 100))
        or (
            background is not None
            and (fmt != "jpg" or not re.fullmatch(r"#[0-9a-fA-F]{6}", background))
        )
    ):
        raise ServiceError("invalid_parameters", "Choose settings supported by the image format.")
    if fmt in FORMATS:
        output_size(metadata, params)


def convert(source, target, metadata, params):
    fmt = params["output"]
    size = output_size(metadata, params)
    options = {}
    if params.get("image_quality") is not None:
        options["quality"] = params["image_quality"]
    with Image.open(source) as original:
        image = ImageOps.exif_transpose(original)
        # Resolve palette and colour-key transparency before filtering the pixels.
        if metadata.get("transparent"):
            image = image.convert("RGBA")
        elif image.mode in {"P", "CMYK", "1"} or fmt in {"jpg", "webp"}:
            image = image.convert("RGB")
        if image.size != size:
            image = image.resize(size, Image.Resampling.LANCZOS)
        if fmt == "jpg" and image.mode == "RGBA":
            matte = Image.new("RGB", size, params.get("jpeg_background") or "#ffffff")
            matte.paste(image, mask=image.getchannel("A"))
            image = matte
        image.save(target, format=FORMATS[fmt], **options)


def gif_frame(source, target, seconds):
    # Seek in presentation order so Pillow applies the GIF disposal and transparency rules.
    with Image.open(source) as image:
        elapsed_ms = 0
        for index in range(image.n_frames):
            image.seek(index)
            elapsed_ms += image.info.get("duration", 0)
            if seconds == 0 or seconds < elapsed_ms / 1000:
                image.convert("RGBA").save(target, format="PNG")
                return
    raise ServiceError("invalid_frame", "Choose a frame inside the source duration.")
