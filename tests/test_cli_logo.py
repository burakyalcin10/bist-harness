"""CSE-481 Engineering Economics — Educational use only. Not investment advice."""

import hashlib
import tomllib
from pathlib import Path

import pytest

from bist_harness.cli import logo

REPO = Path(__file__).resolve().parents[1]
ASSET = REPO / "src" / "bist_harness" / "cli" / "assets" / "logo.svg"
SOURCE = Path(r"C:\Users\burak\OneDrive\Masaüstü\econproject\Bsvg.svg")


def test_svg_parser_reads_two_rects_and_one_path():
    shapes, viewbox = logo.load_svg_shapes(ASSET)
    rects = [s for s in shapes if s.kind == "rect"]
    paths = [s for s in shapes if s.kind == "path"]
    assert len(rects) == 2
    assert len(paths) == 1
    assert viewbox == (0.0, 0.0, 932.0, 1107.0)
    assert paths[0].stroke_width == pytest.approx(29.9)
    assert len(paths[0].subpaths) == 2
    assert all(len(sp) >= 16 for sp in paths[0].subpaths)


def test_rasterize_has_holes():
    shapes, viewbox = logo.load_svg_shapes(ASSET)
    mask = logo.rasterize(shapes, viewbox, rows=16)
    h, w = len(mask), len(mask[0])
    assert h == 32

    def at(vx: float, vy: float) -> bool:
        return mask[min(h - 1, int(vy / 1107 * h))][min(w - 1, int(vx / 932 * w))]

    assert at(465, 336)  # upper filled rect
    assert at(465, 772)  # lower filled rect
    assert not at(110, 553)  # between the outline and the rects, left middle
    assert at(15, 553) or at(15, 600)  # outline ring on the left edge
    assert at(15, 700)


def test_half_blocks_maps_pixel_pairs():
    mask = [[True, True, False, False], [True, False, True, False]]
    assert logo.half_blocks(mask) == ["█▀▄ "]


def test_render_height_and_width():
    lines = logo.render(16)
    assert len(lines) == 16
    assert len({len(line) for line in lines}) == 1
    assert set("".join(lines)) <= set("█▀▄ ")
    assert "█" in "".join(lines)


def test_render_falls_back_to_ascii_on_error(monkeypatch):
    logo._CACHE.clear()
    real = logo.rasterize

    def boom(*a, **k):
        raise RuntimeError("no pillow today")

    monkeypatch.setattr(logo, "rasterize", boom)
    assert logo.render(16) == logo.ASCII_LOGO
    # the failure is not cached: once the error is gone the real logo comes back
    monkeypatch.setattr(logo, "rasterize", real)
    assert logo.render(16) != logo.ASCII_LOGO
    logo._CACHE.clear()


def test_render_returns_immutable_tuple():
    lines = logo.render(16)
    assert isinstance(lines, tuple)
    assert logo.render(16) is lines  # successful renders are cached


def test_ascii_logo_is_plain_ascii():
    assert 7 <= len(logo.ASCII_LOGO) <= 12
    assert all(line.isascii() for line in logo.ASCII_LOGO)


@pytest.mark.skipif(not SOURCE.exists(), reason="portfolio logo source not on this machine")
def test_asset_is_the_portfolio_logo():
    assert (
        hashlib.sha256(ASSET.read_bytes()).hexdigest()
        == hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    )


def test_entry_point_declared():
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["scripts"]["bist"] == "bist_harness.cli.__main__:main"
