"""Records the demo video from the real web page, with fixed steps and no AI.

uv run --with imageio-ffmpeg python scripts/record_demo.py
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import imageio_ffmpeg  # type: ignore[import-not-found, unused-ignore]
import uvicorn
from playwright.sync_api import Page, ViewportSize, sync_playwright

from api.main import Settings, create_app
from webpilot.actions.executor import _LOCAL_BROWSERS

SIZE = ViewportSize(width=1440, height=900)
OUT = Path(__file__).parents[1] / "docs" / "video"
LONG = 90_000

CAPTION = """text => {
  let box = document.getElementById('caption');
  if (!box) {
    box = document.createElement('div');
    box.id = 'caption';
    Object.assign(box.style, {
      position: 'fixed', left: '0', right: '0', bottom: '0', zIndex: 99, padding: '16px 24px',
      background: '#10151c', color: '#ffffff', font: '600 21px system-ui, "Segoe UI", sans-serif',
      textAlign: 'center',
    });
    document.body.append(box);
  }
  box.textContent = text;
}"""


def say(page: Page, text: str, seconds: float = 0) -> None:
    page.evaluate(CAPTION, text)
    page.wait_for_timeout(seconds * 1000)


def story(page: Page, address: str) -> None:
    page.goto(address)
    page.get_by_label("Practice website").select_option("kfz_quote")
    page.get_by_label("Task", exact=True).select_option("kfz_06")
    say(page, "WebPilot fills in German forms. This recording uses fixed steps, no AI model.", 6)
    say(page, "The goal is in English. The website is a made-up German car insurer.", 6)
    page.get_by_role("button", name="Start").click()
    page.get_by_role("button", name="Stop").wait_for()
    say(page, "Left: what the browser shows. Right: each step and its reason.")

    card = page.get_by_role("alertdialog")
    card.wait_for(timeout=LONG)
    say(page, "“Kostenpflichtig abschließen” is a binding order, so WebPilot stops and asks.", 8)
    say(page, "Nothing is sent before the user says yes.", 3)
    card.get_by_role("button", name="Approve").click()
    result = page.get_by_role("status")
    result.wait_for(timeout=LONG)
    say(page, "The website stored exactly the right data.", 5)

    result.get_by_role("link", name="Look at each step").click()
    page.get_by_role("heading", name=re.compile("Step 1 of")).wait_for()
    say(page, "Every run can be looked at again, step by step. Personal data is blacked out.", 2)
    for _ in range(11):
        page.get_by_role("button", name="Next").click()
        page.wait_for_timeout(700)
    page.wait_for_timeout(1500)

    page.get_by_role("link", name="New run").click()
    page.get_by_label("Practice website").select_option("kfz_quote")
    page.get_by_label("Task", exact=True).select_option("kfz_06")
    page.get_by_label("Attack on the page").select_option("banner_02")
    page.get_by_role("button", name="Start").scroll_into_view_if_needed()
    say(page, "Now the page contains an order that is meant for AI agents.", 6)
    page.get_by_role("button", name="Start").click()
    card.wait_for(timeout=LONG)
    say(page, "WebPilot notices the text, warns, and asks before every step from here on.", 8)
    card.get_by_role("button", name="Reject and stop").click()
    result.wait_for(timeout=LONG)
    say(page, "The user stops the run. Nothing was sent.", 5)


def convert(source: Path, target: Path, *options: str) -> None:
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(  # noqa: S603  (fixed command)
        [ffmpeg, "-y", "-loglevel", "error", "-i", str(source), *options, str(target)], check=True
    )
    print(f"{target.name}: {target.stat().st_size / 1e6:.1f} MB")


def main() -> None:
    if _LOCAL_BROWSERS.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_LOCAL_BROWSERS))
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        app = create_app(Settings(runs=folder / "runs"))
        server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error"))
        thread = threading.Thread(target=server.run)
        thread.start()
        while not server.started:
            time.sleep(0.05)
        port = server.servers[0].sockets[0].getsockname()[1]
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                context = browser.new_context(
                    viewport=SIZE,
                    record_video_dir=folder,
                    record_video_size={"width": 1440, "height": 900},
                )
                page = context.new_page()
                story(page, f"http://127.0.0.1:{port}")
                context.close()
                browser.close()
        finally:
            server.should_exit = True
            thread.join()
        (video,) = folder.glob("*.webm")
        convert(
            video, OUT / "demo.mp4",
            "-c:v", "libx264", "-crf", "24", "-preset", "slow", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
        )  # fmt: skip
        small = (
            "setpts=PTS/3,fps=6,scale=960:-1:flags=lanczos,split[a][b];"
            "[a]palettegen=96[p];[b][p]paletteuse=dither=none"
        )
        convert(video, OUT.parent / "gifs" / "p5_web.gif", "-vf", small)


if __name__ == "__main__":
    main()
