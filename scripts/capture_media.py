"""Regenerates the README images from a fresh scripted run (synthetic data only)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from PIL import Image

from webpilot.cli import main

DOCS = Path(__file__).parents[1] / "docs"


def capture() -> None:
    with tempfile.TemporaryDirectory() as folder:
        if main(["demo", "--runs", folder]) != 0:
            raise SystemExit("the demo failed")
        frames = [Image.open(p).convert("RGB") for p in sorted(Path(folder).glob("*/step_*.png"))]
        stills, clips = DOCS / "images" / "p1", DOCS / "gifs"
        for target in (stills, clips):
            target.mkdir(parents=True, exist_ok=True)
        frames[1].save(stills / "set_of_marks.png", optimize=True)
        small = [f.resize((800, 500)).quantize(64) for f in frames]
        small[0].save(
            clips / "p1_first_run.gif",
            save_all=True,
            append_images=small[1:],
            duration=[600] * (len(small) - 1) + [2_000],
            loop=0,
        )


if __name__ == "__main__":
    capture()
