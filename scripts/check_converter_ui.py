"""Real uploads, edits, worker, downloads and reuse in the browser."""

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from conversion_fixtures import build_edit_source, build_fixtures
from local_instance import running_instance
from PIL import Image
from playwright.sync_api import expect, sync_playwright


def check_edits(page, root, screenshots):
    source = build_edit_source(root / "signal.mp4")
    page.get_by_label("Choose media file", exact=True).set_input_files(source)
    output = page.get_by_role("combobox", name="What would you like to do?", exact=True)
    quality = page.get_by_role("combobox", name="Video quality", exact=True)
    limit = page.get_by_role("combobox", name="Maximum resolution", exact=True)
    start = page.get_by_label("Start (seconds)", exact=True)
    end = page.get_by_label("End (seconds)", exact=True)
    submit = page.get_by_role("button", name="Add conversion to queue", exact=True)
    expect(output).to_have_value("mp4", timeout=20000)
    expect(quality).to_have_value("small")
    quality.focus()
    page.keyboard.press("ArrowDown")
    expect(quality).to_have_value("balanced")
    page.keyboard.press("Tab")
    expect(limit).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(limit).to_have_value("360")
    page.keyboard.press("Tab")
    expect(start).to_be_focused()
    page.keyboard.type("0,63")
    page.keyboard.press("Tab")
    expect(end).to_be_focused()
    end.fill("0.2")
    expect(submit).to_be_disabled()
    expect(page.locator("#clip-hint")).to_contain_text("before the end")
    end.fill("2.5")
    expect(submit).to_be_disabled()
    end.fill("1.63")
    expect(submit).to_be_enabled()
    page.screenshot(path=str(screenshots / "converter-clip-en-1440.png"), full_page=True)
    page.get_by_label("Language", exact=True).select_option("uk")
    expect(page.get_by_role("combobox", name="Якість відео", exact=True)).to_have_value("balanced")
    expect(page.get_by_label("Кінець (секунди)", exact=True)).to_have_value("1.63")
    expect(page.locator("#clip-hint")).to_contain_text("Тривалість фрагмента · 1 с із 2 с")
    for width in (320, 390, 768, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
        if width == 390:
            page.screenshot(path=str(screenshots / "converter-clip-uk-390.png"), full_page=True)
    page.get_by_label("Мова", exact=True).select_option("en")
    end.press("Tab")
    expect(submit).to_be_focused()
    with page.expect_request("**/api/conversions") as request:
        submit.press("Enter")
    assert request.value.post_data_json["parameters"] == {
        "output": "mp4",
        "video_quality": "balanced",
        "max_resolution": 360,
        "trim_start": 0.63,
        "trim_end": 1.63,
    }
    card = (
        page.locator(".task-card")
        .filter(has_text="signal.mp4")
        .filter(has=page.locator(".size-comparison"))
    )
    link = card.get_by_role("link", name="Download result", exact=True)
    expect(link).to_be_visible(timeout=30000)
    with page.expect_download() as download:
        link.click()
    target = root / "clip.mp4"
    download.value.save_as(target)
    expect(card).to_contain_text(f"Source · {source.stat().st_size:,} bytes")
    expect(card).to_contain_text(f"Result · {target.stat().st_size:,} bytes")
    data = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(target)],
            timeout=20,
        )
    )
    video, audio = data["streams"]
    assert (video["width"], video["height"], video["codec_name"], audio["codec_name"]) == (
        640,
        360,
        "h264",
        "aac",
    )
    assert abs(float(data["format"]["duration"]) - 1) <= 1 / 24
    page.reload(wait_until="networkidle")
    expect(card).to_contain_text(f"Result · {target.stat().st_size:,} bytes")
    page.set_viewport_size({"width": 320, "height": 900})
    assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
    page.set_viewport_size({"width": 1440, "height": 1050})
    page.screenshot(path=str(screenshots / "converter-sizes-en.png"), full_page=True)
    card.get_by_role("button", name="Convert", exact=True).click()
    expect(quality).to_have_value("small")
    expect(limit).to_have_value("")
    expect(start).to_have_value("")
    expect(end).to_have_value("")
    output.select_option("mp3")
    expect(quality).to_have_count(0)
    end.fill("0.5")
    with page.expect_request("**/api/conversions") as request:
        submit.click()
    assert request.value.post_data_json["parameters"] == {
        "output": "mp3",
        "bitrate": 192,
        "trim_end": 0.5,
    }
    expect(page.locator(".size-comparison")).to_have_count(3, timeout=30000)


def check_visual_edits(page, root, fixtures, screenshots):
    nav = page.get_by_role("navigation").get_by_role("button", name="convert", exact=True)
    choose = page.get_by_label("Choose media file", exact=True)
    change = page.get_by_role("button", name="Change file", exact=True)
    output = page.get_by_role("combobox", name="What would you like to do?", exact=True)
    submit = page.get_by_role("button", name="Add conversion to queue", exact=True)
    width = page.get_by_label("Width (pixels)", exact=True)
    height = page.get_by_label("Height (pixels)", exact=True)
    quality = page.get_by_role("slider", name="Image quality", exact=True)
    background = page.get_by_label("JPEG background", exact=True)
    nav.click()
    change.click()
    choose.set_input_files(fixtures / "image.png")
    expect(output).to_have_value("png", timeout=20000)
    expect(quality).to_have_count(0)
    width.fill("10000")
    expect(submit).to_be_disabled()
    height.fill("18")
    expect(width).to_have_value("24")
    page.get_by_role("button", name="Original size", exact=True).click()
    expect(width).to_have_value("64")
    output.select_option("jpg")
    width.fill("32")
    expect(height).to_have_value("24")
    quality.press("End")
    expect(quality).to_have_value("100")
    background.fill("#00ff00")
    output.select_option("webp")
    expect(background).to_have_count(0)
    expect(quality).to_have_value("80")
    output.select_option("jpg")
    page.get_by_label("Language", exact=True).select_option("uk")
    expect(page.get_by_label("Тло JPEG", exact=True)).to_have_value("#00ff00")
    expect(page.get_by_label("Якість зображення", exact=True)).to_have_value("100")
    for width_px in (320, 390, 768, 1440):
        page.set_viewport_size({"width": width_px, "height": 980})
        assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
        if width_px in (390, 1440):
            page.locator(".workspace").screenshot(
                path=str(screenshots / f"image-matte-uk-{width_px}.png")
            )
    page.get_by_label("Мова", exact=True).select_option("en")
    with page.expect_request("**/api/conversions") as request:
        submit.click()
    assert request.value.post_data_json["parameters"] == {
        "output": "jpg",
        "image_width": 32,
        "image_quality": 100,
        "jpeg_background": "#00ff00",
    }
    card = (
        page.locator(".task-card")
        .filter(has_text="image.png")
        .filter(has=page.locator(".size-comparison"))
    )
    link = card.get_by_role("link", name="Download result", exact=True)
    expect(link).to_be_visible(timeout=30000)
    with page.expect_download() as download:
        link.click()
    target = root / "matte.jpg"
    download.value.save_as(target)
    with Image.open(target) as image:
        assert image.size == (32, 24) and image.format == "JPEG"
        assert image.getpixel((2, 12))[1] > 230

    nav.click()
    change.click()
    choose.set_input_files(fixtures / "animated.gif")
    expect(output).to_be_visible(timeout=20000)
    output.select_option("gif")
    expect(width).to_have_value("64")
    expect(page.locator(".source-facts")).to_contain_text("0.36 s")
    start = page.get_by_label("Start (seconds)", exact=True)
    duration = page.get_by_label("Duration (seconds)", exact=True)
    preview = page.get_by_role("button", name="Preview GIF", exact=True)
    start.fill("0.35")
    expect(preview).to_be_disabled()
    expect(submit).to_be_disabled()
    start.fill("0,12")
    duration.fill("0.24")
    preview.click()
    result = page.locator(".preview-result")
    link = result.get_by_role("link", name="Download result", exact=True)
    expect(link).to_be_visible(timeout=30000)
    expect(submit).to_have_count(0)
    expect(result).to_contain_text("3 frames")
    expect(result).to_contain_text("0.24 s")
    for width_px in (320, 390, 768, 1440):
        page.set_viewport_size({"width": width_px, "height": 950})
        assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
    page.locator(".workspace").screenshot(path=str(screenshots / "gif-preview-en.png"))
    with page.expect_download() as download:
        link.click()
    target = root / "preview.gif"
    download.value.save_as(target)
    image_url = result.locator("img").evaluate("img => img.src")
    assert target.read_bytes() == page.request.get(image_url).body()
    with Image.open(target) as image:
        assert image.n_frames == 3 and image.size == (64, 48)
        assert image.convert("RGB").getpixel((4, 4))[2] > 100
        image.seek(2)
        assert image.convert("RGB").getpixel((4, 4))[0] > 230
    duration.fill("0.2")
    expect(link).to_have_count(0)
    output.select_option("frame")
    moment = page.get_by_label("Frame time (seconds)", exact=True)
    moment.fill("0.36")
    expect(submit).to_be_disabled()
    moment.fill("0,24")
    page.get_by_role("button", name="Preview frame", exact=True).click()
    expect(link).to_be_visible(timeout=30000)
    with page.expect_download() as download:
        link.click()
    target = root / "still.png"
    download.value.save_as(target)
    with Image.open(target) as image:
        assert image.format == "PNG" and image.convert("RGB").getpixel((4, 4)) == (255, 255, 0)
    page.get_by_label("Language", exact=True).select_option("uk")
    expect(page.get_by_label("Час кадру (секунди)", exact=True)).to_have_value("0,24")
    expect(result.get_by_role("img", name="Попередній перегляд кадру")).to_be_visible()
    page.set_viewport_size({"width": 320, "height": 950})
    assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
    page.locator(".workspace").screenshot(path=str(screenshots / "frame-preview-uk-320.png"))
    result.get_by_role("button", name="Відкрити завдання", exact=True).click()
    expect(page.locator(".size-comparison")).to_have_count(6, timeout=20000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium")
    parser.add_argument("--screenshots", type=Path, default=Path(".ui-artifacts"))
    args = parser.parse_args()
    args.screenshots.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory() as temporary,
        running_instance() as base,
        sync_playwright() as p,
    ):
        root = Path(temporary)
        fixtures = build_fixtures(root / "inputs")
        browser = p.chromium.launch(executable_path=args.chromium or shutil.which("google-chrome"))
        page = browser.new_page(viewport={"width": 1440, "height": 1050}, reduced_motion="reduce")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(base + "/#convert", wait_until="networkidle")
        page.get_by_label("Choose media file", exact=True).set_input_files(fixtures / "rotated.mov")
        choice = page.get_by_role("combobox", name="What would you like to do?", exact=True)
        expect(choice).to_be_visible(timeout=20000)
        expect(page.locator(".source-facts")).to_contain_text("90 × 160")
        choice.select_option("gif")
        page.get_by_label("Duration (seconds)", exact=True).fill("0.3")
        # Changing the language retains this file/operation and the selected clip duration.
        page.get_by_label("Language", exact=True).select_option("uk")
        expect(
            page.get_by_role("combobox", name="Що ви хочете зробити?", exact=True)
        ).to_have_value("gif")
        expect(page.get_by_label("Тривалість (секунди)", exact=True)).to_have_value("0.3")
        for width in (320, 390, 768, 1440):
            page.set_viewport_size({"width": width, "height": 1050})
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
            if width in (390, 1440):
                page.screenshot(
                    path=str(args.screenshots / f"converter-rotated-uk-{width}.png"), full_page=True
                )
        page.get_by_label("Мова", exact=True).select_option("en")
        page.get_by_role("button", name="Add conversion to queue", exact=True).click()
        result = page.get_by_role("link", name="Download result", exact=True)
        expect(result).to_be_visible(timeout=30000)
        with page.expect_download() as download:
            result.click()
        target = root / "portrait.gif"
        download.value.save_as(target)
        with Image.open(target) as image:
            assert image.size == (90, 160) and image.n_frames > 1
            for frame in range(image.n_frames):
                image.seek(frame)
                image.load()
        page.reload(wait_until="networkidle")
        expect(result).to_be_visible()
        # After reload, recover the retained asset through history rather than
        # assuming that the unsaved upload form still exists in browser memory.
        page.get_by_role("button", name="Choose conversion", exact=True).click()
        page.get_by_role("button", name="Change file", exact=True).click()
        page.get_by_label("Choose media file", exact=True).set_input_files(fixtures / "silent.mp4")
        expect(choice).to_be_visible(timeout=20000)
        assert "mp3" not in choice.locator("option").evaluate_all(
            "options => options.map(o => o.value)"
        )
        page.get_by_role("button", name="Change file", exact=True).click()
        page.get_by_label("Choose media file", exact=True).set_input_files(
            fixtures / "oriented.jpg"
        )
        expect(choice).to_be_visible(timeout=20000)
        expect(page.locator(".source-facts")).to_contain_text("48 × 64")
        page.screenshot(
            path=str(args.screenshots / "converter-oriented-photo-en.png"), full_page=True
        )
        page.get_by_role("button", name="Change file", exact=True).click()
        page.get_by_label("Language", exact=True).select_option("uk")
        page.get_by_label("Обрати медіафайл", exact=True).set_input_files(
            fixtures / "animated.webp"
        )
        expect(page.get_by_role("alert")).to_contain_text("Для анімації використовуйте")
        page.get_by_label("Мова", exact=True).select_option("en")
        check_edits(page, root, args.screenshots)
        check_visual_edits(page, root, fixtures, args.screenshots)
        assert not errors, errors
        browser.close()
        print(
            "Converter passed: orientation, GIF, silent source, EN/UK, keyboard, 320-1440px, "
            "trimmed MP4, exact sizes, reload, MP3 reuse, linked image dimensions, "
            "JPEG background, GIF and PNG frame previews."
        )


if __name__ == "__main__":
    main()
