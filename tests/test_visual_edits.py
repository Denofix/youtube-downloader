"""Stage 6c. Check delivered pixels, timing and repeat use of queue results."""

from io import BytesIO

import pytest
from conftest import work
from conversion_fixtures import build_edit_source, rotate_track
from PIL import Image, ImageChops, ImageStat
from service import media
from service.api import Parameters
from test_api_and_queue import inspect


@pytest.fixture(scope="session")
def video(tmp_path_factory):
    return build_edit_source(tmp_path_factory.mktemp("visual") / "signal.mp4")


@pytest.fixture
def animation(tmp_path):
    frames = [Image.new("RGB", (80, 60), color) for color in ("red", "blue", "yellow")]
    path = tmp_path / "variable.gif"
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=[160, 320, 80], loop=0)
    return path


def convert(source, directory, output, **options):
    params = Parameters(output=output, **options).model_dump()
    target, _ = media.convert(source, media.probe(source), params, directory)
    return Image.open(target)


@pytest.mark.parametrize(
    "size,option,expected",
    [
        ((120, 90), {"image_width": 42}, (42, 32)),
        ((60, 120), {"image_height": 91}, (46, 91)),
        ((48, 48), {"image_height": 75}, (75, 75)),
        ((1, 120), {"image_height": 2}, (1, 2)),
    ],
)
def test_linked_dimensions(tmp_path, size, option, expected):
    source = tmp_path / "image.png"
    Image.new("RGB", size, "orange").save(source)
    with convert(source, tmp_path, "png", **option) as image:
        assert image.size == expected


def test_resize_after_exif_rotation(tmp_path):
    source = tmp_path / "phone.jpg"
    photo = Image.new("RGB", (64, 48), "red")
    photo.paste("blue", (32, 0, 64, 48))
    exif = photo.getexif()
    exif[274] = 6
    photo.save(source, exif=exif)
    with convert(source, tmp_path, "png", image_width=24) as image:
        assert image.size == (24, 32)
        assert image.getpixel((12, 3))[0] > 220 and image.getpixel((12, 29))[2] > 220
        assert image.getexif().get(274, 1) == 1


def test_alpha_and_jpeg_background_from_same_png(tmp_path):
    source = tmp_path / "layers.png"
    rgba = Image.new("RGBA", (120, 60), (255, 0, 0, 0))
    rgba.paste((255, 0, 0, 128), (40, 0, 80, 60))
    rgba.paste((255, 0, 0, 255), (80, 0, 120, 60))
    rgba.save(source)
    for output in ("webp", "png"):
        with convert(source, tmp_path, output, image_width=60) as image:
            assert [image.getpixel((x, 15))[3] for x in (10, 30, 50)] == [0, 128, 255]
    with convert(
        source, tmp_path, "jpg", image_height=30, image_quality=95, jpeg_background="#0000ff"
    ) as image:
        assert image.mode == "RGB" and image.size == (60, 30)
        for x, colour in [(10, (0, 0, 255)), (30, (128, 0, 127)), (50, (255, 0, 0))]:
            assert image.getpixel((x, 15)) == pytest.approx(colour, abs=5)
    with convert(source, tmp_path, "jpg") as image:
        assert image.getpixel((10, 15)) == pytest.approx((255, 255, 255), abs=4)


@pytest.mark.parametrize("output", ["jpg", "webp"])
def test_quality_changes_decoded_detail(tmp_path, output):
    source = tmp_path / "texture.png"
    texture = Image.frombytes(
        "L", (128, 96), bytes((x * 37 + x // 113) % 256 for x in range(128 * 96))
    )
    texture.save(source)
    errors = []
    for quality in (10, 95):
        with convert(source, tmp_path, output, image_quality=quality) as image:
            errors.append(
                ImageStat.Stat(ImageChops.difference(image.convert("L"), texture)).mean[0]
            )
    assert errors[1] < errors[0]


@pytest.mark.parametrize(
    "moment,colour",
    [
        (0, (255, 0, 0)),
        (0.159999, (255, 0, 0)),
        (0.16, (0, 0, 255)),
        (0.479, (0, 0, 255)),
        (0.48, (255, 255, 0)),
        (0.559, (255, 255, 0)),
    ],
)
def test_frame_uses_gif_delays(animation, tmp_path, moment, colour):
    with convert(animation, tmp_path, "frame", frame_time=moment) as image:
        assert image.format == "PNG" and image.n_frames == 1
        assert image.getpixel((20, 20)) == (*colour, 255)


@pytest.mark.parametrize("moment,channel", [(0, 0), (0.9999, 0), (1, 2), (1.997, 2)])
def test_video_frame_inside_a_gop(video, tmp_path, moment, channel):
    source = rotate_track(video, tmp_path / "phone.mp4")
    with convert(source, tmp_path, "frame", frame_time=moment) as image:
        assert image.format == "PNG" and image.size == (540, 960)
        assert image.getpixel((50, 50))[channel] > 220


def test_cut_inside_a_gif_frame_and_stop_at_end(animation, tmp_path):
    with convert(animation, tmp_path, "gif", start=0.15, duration=5, fps=10) as image:
        assert image.n_frames == 5
        delays, pixels = [], []
        for frame in range(image.n_frames):
            image.seek(frame)
            pixels.append(image.convert("RGB").getpixel((5, 5)))
            delays.append(image.info["duration"])
        assert pixels == [(255, 0, 0)] + [(0, 0, 255)] * 3 + [(255, 255, 0)]
        # The last 10 ms is extended to the 20 ms minimum for browser playback.
        assert delays == [100, 100, 100, 100, 20]


@pytest.mark.parametrize("output", ["gif", "frame"])
def test_preview_and_download_share_one_asset(client, store, video, output):
    asset = inspect(client, store, video)
    params = (
        dict(output="gif", start=0.75, duration=0.5, fps=10, width=320)
        if output == "gif"
        else dict(output="frame", frame_time=1.2)
    )
    queued = client.post("/api/conversions", json={"asset_id": asset["id"], "parameters": params})
    assert queued.status_code == 202
    task = work(store)
    assert task["state"] == "completed", task
    result = client.get("/api/tasks/" + task["id"]).json()["result"]
    url = "/api/assets/" + result["asset_id"]
    preview = client.get(url + "/preview")
    download = client.get(url + "/file")
    assert preview.status_code == download.status_code == 200
    assert preview.content == download.content and result["preview"]
    assert result["result_bytes"] == len(download.content)
    with Image.open(BytesIO(download.content)) as image:
        if output == "gif":
            assert result["visual"] == {"width": 320, "height": 180, "duration": 0.5, "frames": 5}
            assert image.n_frames == 5
            for i in range(5):
                image.seek(i)
                assert image.info["duration"] == 100
                assert image.convert("RGB").getpixel((5, 5))[0 if i < 3 else 2] > 220
        else:
            assert result["visual"] == {"width": 960, "height": 540, "frames": 1}
            assert image.format == "PNG" and image.getpixel((5, 5))[2] > 220
            assert client.get(url).json()["name"].endswith("frame.png")
    assert store.claim() is None
    if output == "frame":
        response = client.post(
            "/api/conversions",
            json={
                "asset_id": result["asset_id"],
                "parameters": {"output": "webp", "image_width": 160},
            },
        )
        assert response.status_code == 202
        assert work(store)["result"]["visual"] == {"width": 160, "height": 90, "frames": 1}


def test_invalid_settings_rejected_before_queue(client, store, animation, tmp_path):
    source = tmp_path / "thin.png"
    Image.new("RGB", (1000, 1)).save(source)
    still = inspect(client, store, source)["id"]
    gif = inspect(client, store, animation)["id"]
    for asset, requests in [
        (
            still,
            [
                {"output": "png", "image_width": 0},
                {"output": "png", "image_height": True},
                {"output": "jpg", "image_quality": 0},
                {"output": "webp", "image_quality": 101},
                {"output": "png", "image_quality": 90},
                {"output": "webp", "jpeg_background": "#001122"},
                {"output": "jpg", "jpeg_background": "red"},
                {"output": "png", "image_width": 5, "image_height": 5},
                {"output": "webp", "image_width": 16384},
                {"output": "jpg", "image_width": 65501},
                {"output": "png", "image_height": 200},
                {"output": "frame"},
            ],
        ),
        (
            gif,
            [
                {"output": "frame", "frame_time": 0.56},
                {"output": "frame", "frame_time": -1},
                {"output": "frame", "frame_time": True},
                {"output": "gif", "frame_time": 0},
                {"output": "frame", "image_width": 12},
                {"output": "gif", "image_quality": 80},
                {"output": "gif", "start": 0.55},
                {"output": "gif", "duration": 0.1, "fps": 10},
            ],
        ),
    ]:
        for options in requests:
            response = client.post(
                "/api/conversions", json={"asset_id": asset, "parameters": options}
            )
            assert response.status_code in (400, 422), options
    assert store.claim() is None
