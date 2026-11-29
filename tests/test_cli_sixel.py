"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Tests for the small Sixel encoder used to draw charts in the terminal.
"""

from __future__ import annotations

import time
from pathlib import Path

from PIL import Image

from bist_harness.cli import sixel


def test_encode_frames_sequence() -> None:
    out = sixel.encode(Image.new("RGB", (7, 5), (10, 20, 30)))
    assert out.startswith("\x1bPq")
    assert out.endswith("\x1b\\")
    assert '"1;1;7;5' in out


def test_colour_registers_scaled_to_100() -> None:
    out = sixel.encode(Image.new("RGB", (4, 6), (255, 0, 0)))
    assert "#0;2;100;0;0" in out


def test_band_count() -> None:
    out = sixel.encode(Image.new("RGB", (5, 12), (0, 0, 255)))
    assert out.count("-") == 1


def test_run_length() -> None:
    out = sixel.encode(Image.new("RGB", (10, 6), (0, 255, 0)))
    assert "!10" in out


def test_alpha_flattened_to_white() -> None:
    out = sixel.encode(Image.new("RGBA", (4, 6), (255, 0, 0, 0)))
    assert "#0;2;100;100;100" in out


def test_clamp_width() -> None:
    assert sixel.clamp_width(10) == 320
    assert sixel.clamp_width(60) == 600
    assert sixel.clamp_width(500) == 1400
    assert sixel.clamp_width(50, cell_px=8) == 400


def test_two_colours_use_carriage_return() -> None:
    img = Image.new("RGB", (4, 6), (255, 0, 0))
    img.paste((0, 0, 255), (2, 0, 4, 6))
    out = sixel.encode(img)
    assert "$" in out
    assert out.count("#") >= 4  # two definitions + two selections


def test_encode_png_scales_and_is_fast(tmp_path: Path) -> None:
    path = tmp_path / "c.png"
    img = Image.new("RGB", (1800, 900), (250, 250, 250))
    for x in range(0, 1800, 40):
        img.paste(((x * 7) % 256, (x * 3) % 256, 90), (x, 100, x + 20, 800))
    img.save(path)
    start = time.perf_counter()
    out = sixel.encode_png(path, width=900)
    assert time.perf_counter() - start < 1.0
    assert '"1;1;900;450' in out
